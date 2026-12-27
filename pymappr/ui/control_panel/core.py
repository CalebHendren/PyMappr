"""ControlPanel: the mixins put together, plus the footer."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from pymappr.ui.control_panel.data_tab import DataTabMixin
from pymappr.ui.control_panel.layers_tab import LayersTabMixin
from pymappr.ui.control_panel.map_tab import MapTabMixin
from pymappr.ui.control_panel.values import ValuesMixin
from pymappr.ui.control_panel.widgets import WidgetsMixin
from pymappr.ui import theme
from pymappr.ui.controls import ColorWell, TabView
from pymappr.ui.tooltip import Tooltip


class ControlPanel(ttk.Frame, WidgetsMixin, DataTabMixin, MapTabMixin,
                   LayersTabMixin, ValuesMixin):
    """The tabbed inspector beside or below the map. It owns the Tk variables and forwards
    changes to the app's handler methods; the app owns the renderer and
    the data."""

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.layer_vars: dict[str, tk.BooleanVar] = {}
        self.fill_vars: dict[str, tk.BooleanVar] = {}
        self.point_vars: dict[str, tk.BooleanVar] = {}
        self.label_vars: dict[str, tk.BooleanVar] = {}
        # Colour wells, keyed by the Tk name of the var they set
        # (StringVar itself is unhashable), so restoring a project can
        # repaint them to match the values it loaded.
        self._color_buttons: dict[str, ColorWell] = {}

        self.notebook = TabView(self)
        # The footer packs to the bottom edge first so the notebook fills
        # whatever height remains above it.
        self._build_footer()
        self.notebook.pack(fill="both", expand=True)

        data_tab = self._scroll_tab("Data")
        # The legend carries enough settings now to want its own tab rather
        # than a very long scroll under the data controls.
        legend_tab = self._scroll_tab("Legend")
        map_tab = self._scroll_tab("Map")
        layers_tab = self._scroll_tab("Layers")
        labels_tab = self._scroll_tab("Labels")

        self._build_presets_section(data_tab)
        self._build_data_section(data_tab)
        self._build_legend_section(legend_tab)

        self._build_view_section(map_tab)
        self._build_graticule_section(map_tab)
        self._build_decorations_section(map_tab)
        self._build_inset_section(map_tab)
        self._init_export_settings()

        self._build_layers_tab(layers_tab)
        self._build_labels_tab(labels_tab)
        theme.dress(self)

    # -------------------------------------------------------------- footer

    def _build_footer(self) -> None:
        """The support button, below every tab until the user hides it."""
        if self.app.kofi_dismissed():
            return
        self._kofi_row = ttk.Frame(self)
        self._kofi_row.pack(side="bottom", fill="x")
        ttk.Separator(self._kofi_row, orient="horizontal").pack(fill="x")
        bar = ttk.Frame(self._kofi_row)
        bar.pack(fill="x", padx=theme.px(12), pady=theme.px(8))
        ttk.Button(bar, text="\N{BLACK HEART SUIT} Support on Ko-fi",
                   command=self.app.on_open_kofi).pack(
            side="left", fill="x", expand=True)
        self._kofi_dismiss = ttk.Button(
            bar, text="\N{MULTIPLICATION SIGN}", width=2,
            style="Toolbutton", command=self._dismiss_kofi)
        self._kofi_dismiss.pack(side="left", padx=(theme.px(4), 0))
        Tooltip(self._kofi_dismiss, "Hide this button")

    def _dismiss_kofi(self) -> None:
        """Hide the footer's Ko-fi button for good (the Help menu keeps the
        link)."""
        self.app.on_dismiss_kofi()
        self._kofi_row.destroy()
