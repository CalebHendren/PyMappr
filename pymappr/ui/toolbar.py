"""The window's toolbar, and matplotlib's navigation driven from it.

matplotlib's own Tk toolbar does the work (view history, the pan and zoom
tools, the read-out of the pointer's coordinates) but is never shown: its
buttons are plain tk ones. Its "Configure subplots" has no counterpart
here, since it moves nothing on this figure (the renderer places the map
itself), and its "Save" is the app's own Save Map As.
"""

from __future__ import annotations

from tkinter import ttk

from matplotlib.backends.backend_tkagg import NavigationToolbar2Tk

from pymappr.ui import theme
from pymappr.ui.controls import ToolItem


class MapNavigation(NavigationToolbar2Tk):
    """matplotlib's toolbar without its buttons. ``on_change`` is called
    whenever a tool is switched or the view history moves."""

    toolitems = ()
    on_change = None

    def __init__(self, canvas, window):
        super().__init__(canvas, window, pack_toolbar=False)

    def set_message(self, s: str) -> None:
        # Over a raster basemap matplotlib adds a line with the pixel's
        # colour. A second line makes the status bar taller and the map
        # shorter, so the map jumped as the pointer came and went.
        super().set_message(s.partition("\n")[0])

    def _changed(self) -> None:
        if self.on_change is not None:
            self.on_change()

    def pan(self, *args) -> None:
        super().pan(*args)
        self._changed()

    def zoom(self, *args) -> None:
        super().zoom(*args)
        self._changed()

    def set_history_buttons(self) -> None:
        self._changed()

    def can_go(self, step: int) -> bool:
        """Whether the view history has a view *step* places away."""
        # _nav_stack is private, and matplotlib offers no other way to ask.
        target = self._nav_stack._pos + step
        return 0 <= target < len(self._nav_stack)


class Toolbar(ttk.Frame):
    """The row of items across the top of the window: data at the left,
    getting around the map in the middle, output at the right."""

    def __init__(self, master, app, navigation: MapNavigation):
        super().__init__(master)
        self.navigation = navigation
        row = ttk.Frame(self, padding=(theme.px(8), theme.px(4)))
        row.pack(fill="x")
        ttk.Separator(self, orient="horizontal").pack(fill="x")

        self._group(row, "left", (
            ("add-data", "Add Data", app.on_add_file,
             "Add points from a CSV, TSV or Excel file"),
            ("add-points", "Enter Points", app.on_manual_entry,
             "Type or paste coordinates")))
        self.inspector_item = self._group(row, "right", (
            ("export", "Save Map", app.on_save_image,
             "Save the map as an image, PDF or SVG"),
            ("inspector", "Inspector", app.toggle_inspector,
             "Show or hide the inspector")))[1]
        # What is left over goes evenly to both sides of the middle group.
        middle = ttk.Frame(row)
        middle.pack(expand=True)
        (_home, self._back, self._forward, self._pan,
         self._zoom) = self._group(middle, "left", (
             ("home", "Home", navigation.home, "Go back to the first view"),
             ("back", "Back", navigation.back, "Previous view"),
             ("forward", "Forward", navigation.forward, "Next view"),
             ("pan", "Pan", navigation.pan, "Drag the map around"),
             ("zoom-area", "Zoom Area", navigation.zoom,
              "Drag a box around the area to zoom to")))
        self._group(middle, "left", (
            ("zoom-out", "Zoom Out", lambda: app.zoom_step(1 / 1.5), ""),
            ("zoom-in", "Zoom In", lambda: app.zoom_step(1.5), "")))
        navigation.on_change = self.refresh
        self.refresh()

    @staticmethod
    def _group(parent, side: str, items) -> list[ToolItem]:
        frame = ttk.Frame(parent)
        frame.pack(side=side, padx=theme.px(6))
        made = []
        for icon, label, command, tooltip in items:
            item = ToolItem(frame, icon, label, command, tooltip)
            item.pack(side="left", padx=theme.px(1))
            made.append(item)
        return made

    def set_inspector_side(self, side: str) -> None:
        """Draw the inspector's icon with its panel on that side."""
        self.inspector_item.set_icon(
            "inspector" if side == "right" else f"inspector-{side}")

    def refresh(self) -> None:
        """Match the items to the navigation's state."""
        mode = self.navigation.mode.name
        self._pan.set_checked(mode == "PAN")
        self._zoom.set_checked(mode == "ZOOM")
        self._back.set_enabled(self.navigation.can_go(-1))
        self._forward.set_enabled(self.navigation.can_go(1))
