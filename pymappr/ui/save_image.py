"""Save-map-as dialog: pick an image format, resolution and DPI.

Replaces the old one-click "Save map as PNG" / "Save map as TIFF"
buttons with a single "Save map as..." entry point. The map keeps its
on-screen geometry, or is scaled to a chosen print width; the chosen DPI
sets how many pixels that becomes, shown live as the output resolution.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from pymappr.export.image import (AS_ON_SCREEN, DPI_CHOICES, FORMATS,
                                  PRINT_WIDTHS, VECTOR_FORMATS,
                                  parse_print_width)
from pymappr.ui import theme
from pymappr.ui.controls import form_row, group
from pymappr.ui.dialog import Dialog


class SaveImageDialog(Dialog):
    """Choose format + resolution/DPI, then write the map to disk."""

    def __init__(self, master, app):
        super().__init__(master, "Save Map As")
        self.app = app

        self._labels = [label for label, _key, _ext in FORMATS]
        self._by_label = {label: (key, ext)
                          for label, key, ext in FORMATS}

        card = group(self.body, padx=0, pady=0)

        row = form_row(card, "Format:")
        self._format_var = tk.StringVar(value=self._labels[0])
        format_box = ttk.Combobox(row, textvariable=self._format_var,
                                  state="readonly", values=self._labels,
                                  width=30)
        format_box.pack(side="right")
        format_box.bind("<<ComboboxSelected>>",
                        lambda _e: self._update_resolution())

        row = form_row(card, "DPI:")
        stored = str(self.app.panel.dpi_var.get()) or "200"
        self._dpi_var = tk.StringVar(value=stored)
        dpi_box = ttk.Combobox(row, textvariable=self._dpi_var,
                               values=DPI_CHOICES, width=30)
        dpi_box.pack(side="right")
        dpi_box.bind("<<ComboboxSelected>>",
                     lambda _e: self._update_resolution())
        dpi_box.bind("<KeyRelease>", lambda _e: self._update_resolution())

        row = form_row(card, "Print width:")
        self._width_var = tk.StringVar(
            value=str(self.app.panel.export_width_var.get()) or AS_ON_SCREEN)
        width_box = ttk.Combobox(row, textvariable=self._width_var,
                                 values=list(PRINT_WIDTHS), width=30)
        width_box.pack(side="right")
        width_box.bind("<<ComboboxSelected>>",
                       lambda _e: self._update_resolution())
        width_box.bind("<KeyRelease>", lambda _e: self._update_resolution())

        row = form_row(card, "Resolution:")
        self._resolution = ttk.Label(row, text="", style="Secondary.TLabel")
        self._resolution.pack(side="right", padx=(theme.px(24), 0))

        self.buttons(default=("Save\N{HORIZONTAL ELLIPSIS}", self._save),
                     cancel=("Cancel", self.destroy))
        self.bind("<Return>", lambda _e: self._save())
        self._update_resolution()
        self.present()
        self.grab_set()

    # ------------------------------------------------------------- helpers

    def _dpi(self) -> int | None:
        try:
            dpi = int(float(self._dpi_var.get()))
        except (TypeError, ValueError):
            return None
        return dpi if dpi > 0 else None

    def _width_cm(self) -> float | None:
        """The chosen print width; ValueError when it cannot be read."""
        return parse_print_width(self._width_var.get())

    def _figure_size(self) -> tuple[float, float] | None:
        # The saved image size, cropped to the map for a portrait
        # (letterboxed) orientation rather than the on-screen figure, and
        # scaled to the print width when one is chosen.
        try:
            width, height = self.app.renderer.export_size_inches(
                self._width_cm())
            return float(width), float(height)
        except Exception:  # noqa: BLE001 - bad width / unusual state
            return None

    def _update_resolution(self) -> None:
        key = self._by_label[self._format_var.get()][0]
        size = self._figure_size()
        if size is None:
            self._resolution.config(text="\N{EM DASH}")
            return
        printed = (f"{size[0] * 2.54:.1f} \N{MULTIPLICATION SIGN} "
                   f"{size[1] * 2.54:.1f} cm")
        if key in VECTOR_FORMATS:
            self._resolution.config(text=f"vector, {printed}")
            return
        dpi = self._dpi()
        if dpi is None:
            self._resolution.config(text="\N{EM DASH}")
            return
        width = int(round(size[0] * dpi))
        height = int(round(size[1] * dpi))
        self._resolution.config(text=f"{width} \N{MULTIPLICATION SIGN} "
                                     f"{height} px ({printed})")

    # ---------------------------------------------------------------- save

    def _save(self) -> None:
        dpi = self._dpi()
        if dpi is None:
            messagebox.showerror("Save map as",
                                 "Enter a positive whole-number DPI.",
                                 parent=self)
            return
        try:
            width_cm = self._width_cm()
        except ValueError:
            messagebox.showerror("Save map as",
                                 "Enter a print width in centimetres "
                                 "(1-100), or choose one from the list.",
                                 parent=self)
            return
        key, extension = self._by_label[self._format_var.get()]
        label = self._format_var.get()
        path = filedialog.asksaveasfilename(
            parent=self, title="Save map as",
            defaultextension=extension,
            initialfile="map" + extension,
            filetypes=[(label, "*" + extension), ("All files", "*.*")])
        if not path:
            return
        # Persist the chosen DPI and print width as the project's default.
        self.app.panel.dpi_var.set(str(dpi))
        self.app.panel.export_width_var.set(
            self._width_var.get().strip() or AS_ON_SCREEN)
        self.app._busy(True)
        try:
            self.app.renderer.save_image(path, fmt=key, dpi=dpi,
                                         width_cm=width_cm)
        except Exception as exc:  # noqa: BLE001 - show any save error
            self.app._busy(False)
            messagebox.showerror("Could not save map", str(exc),
                                 parent=self)
            return
        self.app._busy(False)
        self.app.set_status(f"Saved map to {path}")
        self.destroy()
