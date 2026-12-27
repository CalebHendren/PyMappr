from __future__ import annotations

import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import matplotlib

matplotlib.use("TkAgg")

from matplotlib.figure import Figure  # noqa: E402

from pymappr import __version__, updates, whats_new  # noqa: E402
from pymappr.files import projects  # noqa: E402
from pymappr.files.projects import DatasetEntry  # noqa: E402
from pymappr.geo.downloads import EXTRA_LAYERS  # noqa: E402
from pymappr.geo.layers import LayerStore  # noqa: E402
from pymappr.handlers import (  # noqa: E402
    DatasetsMixin, MapSettingsMixin, PresetsMixin, ProjectFilesMixin,
    StateMixin)
from pymappr.handlers.presets import BUILT_IN_PRESET  # noqa: E402
from pymappr.handlers.project_files import UNTITLED  # noqa: E402
from pymappr.renderer import MapRenderer  # noqa: E402
from pymappr.styling.decorations import InsetOptions  # noqa: E402
from pymappr.ui import simpledialog, theme  # noqa: E402
from pymappr.ui.control_panel import ControlPanel  # noqa: E402
from pymappr.ui.filter_bar import FilterBar  # noqa: E402
from pymappr.ui.map_canvas import DebouncedFigureCanvasTkAgg  # noqa: E402
from pymappr.ui.menus import build_menus  # noqa: E402
from pymappr.ui.toolbar import MapNavigation, Toolbar  # noqa: E402
from pymappr.ui.whats_new import WhatsNewDialog  # noqa: E402

# Still reachable from here: the tests stub pymappr.app.messagebox and
# pymappr.app.simpledialog, and scripts import the two constants.
__all__ = ["BUILT_IN_PRESET", "UNTITLED", "PyMapprApp", "filedialog", "main",
           "messagebox", "simpledialog"]


class PyMapprApp(ProjectFilesMixin, StateMixin, DatasetsMixin, PresetsMixin,
                 MapSettingsMixin):
    """The main window: the menus, the control panel and the map.

    The panel's handlers live in the mixins of pymappr.handlers, one per
    concern; they share the attributes set up in ``__init__``.
    """

    def __init__(self, root: tk.Tk, store: LayerStore,
                 restore_session: bool = True):
        self.root = root
        self.store = store
        self.entries: list[DatasetEntry] = []
        # The corner the scale bar was last told to sit in, so a
        # drag is only discarded when the user picks a new corner.
        self._scale_bar_corner = "lower left"
        # A dragged scale bar position restored from a project.
        self._scale_bar_anchor: tuple[float, float] | None = None
        # The same two for the inset map.
        self._inset_corner = InsetOptions().position
        self._inset_anchor: tuple[float, float] | None = None
        self.active: int | None = None
        self.project_path: Path | None = None
        self.project_name: str = UNTITLED
        self._asking_system = False
        self._whats_new: WhatsNewDialog | None = None

        icon = store.icon_path()
        if icon is not None:
            try:
                root.iconbitmap(str(icon))
            except tk.TclError:
                pass  # non-Windows platforms

        map_frame = ttk.Frame(root)
        figure = Figure(figsize=(9, 6.5), dpi=100, facecolor="white")
        self.canvas = DebouncedFigureCanvasTkAgg(figure, master=map_frame)
        self.renderer = MapRenderer(figure, store)
        # Never shown: the window's own toolbar drives it.
        self.toolbar = MapNavigation(self.canvas, map_frame)

        self._appearance_var = tk.StringVar(root, value=theme.appearance())
        self._inspector_shown = tk.BooleanVar(root, value=True)
        self._inspector_side = tk.StringVar(root,
                                            value=projects.inspector_side())
        self._menus = build_menus(self)

        self.toolbar_row = Toolbar(root, self, self.toolbar)
        self.toolbar_row.pack(side="top", fill="x")
        self.toolbar_row.inspector_item.set_checked(True)

        # The inspector is packed first, so a narrow window takes its room
        # from the map.
        self.panel = ControlPanel(root, self)
        self._panel_edge = ttk.Separator(root, orient="vertical")
        self._pack_inspector()
        map_frame.pack(side="left", fill="both", expand=True)
        self._map_frame = map_frame

        status_bar = ttk.Frame(map_frame, padding=(theme.px(12), theme.px(5)))
        status_bar.pack(side="bottom", fill="x")
        # Longitude and latitude under the pointer, kept in view by being
        # packed first.
        ttk.Label(status_bar, textvariable=self.toolbar.message,
                  style="Secondary.TLabel").pack(side="right",
                                                 padx=(theme.px(12), 0))
        self.status = ttk.Label(status_bar, text="Ready. Add a data file or "
                                "enter points manually to plot them, or "
                                "explore the map layers.",
                                anchor="w", style="Secondary.TLabel")
        self.status.pack(side="left", fill="x", expand=True)
        ttk.Separator(map_frame, orient="horizontal").pack(side="bottom",
                                                           fill="x")
        # The legend warning currently on show, so a rebuild can withdraw it
        # without clobbering a status message from somewhere else.
        self._legend_warning = ""

        self.filter_bar = FilterBar(map_frame, self.on_filter)
        self.filter_bar.pack(side="bottom", fill="x")
        ttk.Separator(map_frame, orient="horizontal").pack(side="bottom",
                                                           fill="x")
        # The map is packed last, so it takes the room between the toolbar
        # and the bars below it rather than squeezing them.
        self.canvas.get_tk_widget().pack(side="top", fill="both", expand=True)

        # Scroll wheel zooms the map about the cursor.
        self.canvas.mpl_connect("scroll_event", self._on_scroll_zoom)

        # Defaults: simple basemap with country borders.
        self.renderer.set_layer("countries", True)
        # Spinning the globe re-centres the projection; keep the panel's
        # centre controls in step with the drag.
        self.renderer.set_globe_rotate_callback(self.on_globe_rotated)
        self.renderer.set_point_click_callback(self.on_point_click)
        theme.dress(root)
        self._size_window()
        self._match_map_to_theme()
        self.canvas.draw()
        self._follow_system_appearance()

        # Everything a project stores, in its pristine state: New project
        # restores this, and unsaved-changes checks compare against it.
        self._default_state = self._collect_state()
        self._clean_snapshot = self._snapshot()
        self._set_title()
        self._presets: dict[str, Path] = {}
        self._built_in = True
        self._refresh_presets()

        # Closing the window autosaves the session for the next launch.
        root.protocol("WM_DELETE_WINDOW", self.on_exit)
        if restore_session:
            self._restore_session()

        # Pre-parse the most-used layers (and prime the on-disk cache) in
        # the background so the first layer toggles feel instant.
        threading.Thread(target=store.warm_cache, daemon=True).start()

        # Once-a-day update check, off the UI thread and after startup.
        root.after(2000, self._auto_update_check)

    # --------------------------------------------------------------- window

    def _set_title(self) -> None:
        # A Mac window is named after its document alone; the menu bar
        # already names the app.
        self.root.title(self.project_name if theme.is_aqua(self.root)
                        else f"PyMappr \N{EN DASH} {self.project_name}")

    def _size_window(self) -> None:
        """The first size and the smallest: big enough for the toolbar,
        small enough for the screen."""
        root = self.root
        root.update_idletasks()
        wide, high = root.winfo_screenwidth(), root.winfo_screenheight()
        least = min(max(theme.px(980), self.toolbar_row.winfo_reqwidth()),
                    wide)
        root.minsize(least, min(theme.px(640), high))
        root.geometry(f"{min(max(theme.px(1280), least), wide)}"
                      f"x{min(theme.px(800), high)}")

    def _pack_inspector(self) -> None:
        before = ({"before": self._map_frame}
                  if hasattr(self, "_map_frame") else {})
        side = self._inspector_side.get()
        below = side == "bottom"
        fill = "x" if below else "y"
        self._panel_edge.configure(
            orient="horizontal" if below else "vertical")
        self.panel.pack(side=side, fill=fill, **before)
        self._panel_edge.pack(side=side, fill=fill, **before)
        self.toolbar_row.set_inspector_side(side)

    def on_inspector_side(self) -> None:
        """Move the inspector to the side picked in the View menu, and
        remember it."""
        side = self._inspector_side.get()
        projects.set_inspector_side(side)
        self.toolbar_row.set_inspector_side(side)
        if self._inspector_shown.get():
            self._pack_inspector()

    def toggle_inspector(self) -> None:
        """Show or hide the panel of settings, giving its room to the
        map (toolbar, View menu)."""
        shown = not self._inspector_shown.get()
        self._inspector_shown.set(shown)
        if shown:
            self._pack_inspector()
        else:
            self.panel.pack_forget()
            self._panel_edge.pack_forget()
        self.toolbar_row.inspector_item.set_checked(shown)
        self._menus.set_inspector_shown(shown)

    # ----------------------------------------------------------------- zoom

    def zoom_step(self, factor: float) -> None:
        """Zoom about the view center (buttons, Ctrl+= / Ctrl+-)."""
        self.renderer.zoom_interactive(factor)

    def _on_scroll_zoom(self, event) -> None:
        if event.inaxes is None or event.x is None:
            return
        factor = 1.25 if event.button == "up" else 1 / 1.25
        self.renderer.zoom_interactive(factor, (event.x, event.y))

    # ----------------------------------------------------------- appearance

    def _apply_theme(self) -> None:
        """Show the appearance picked in the View menu, and remember it."""
        appearance = self._appearance_var.get()
        settings = projects.load_settings()
        settings["theme"] = appearance
        projects.save_settings(settings)
        self._show_appearance(appearance)

    def _show_appearance(self, appearance: str) -> None:
        theme.apply(self.root, appearance)
        self._match_map_to_theme()

    def _match_map_to_theme(self) -> None:
        # Portrait side bars use the UI background so the map sits on a mat.
        self.renderer.set_mat_color(theme.colors().mat)
        self.canvas.draw_idle()

    def _follow_system_appearance(self) -> None:
        """Keep up when the system switches between light and dark while
        the app is open. macOS says so; elsewhere, look whenever the app
        comes back to the front."""
        if theme.is_aqua(self.root):
            self.root.bind("<<AppearanceChanged>>",
                           lambda _e: self._check_system_appearance(),
                           add="+")
        else:
            self.root.bind("<FocusIn>", self._on_focus, add="+")

    def _on_focus(self, event) -> None:
        if event.widget is self.root:
            self._check_system_appearance()

    def _check_system_appearance(self) -> None:
        if self._appearance_var.get() != "auto" or self._asking_system:
            return
        self._asking_system = True

        def ask() -> None:
            # Asking runs a program on macOS and Linux: not on the UI
            # thread. The answer is picked up by polling, since Tk may
            # only be called from its own thread.
            answer.append(theme.system_is_dark())

        def collect() -> None:
            if not answer:
                self.root.after(50, collect)
                return
            self._asking_system = False
            dark = theme.current_mode() == "dark"
            if self._appearance_var.get() == "auto" and answer[0] != dark:
                self._show_appearance("auto")

        answer: list[bool] = []
        threading.Thread(target=ask, daemon=True).start()
        self.root.after(50, collect)

    # ---------------------------------------------------------------- about

    def _about(self) -> None:
        messagebox.showinfo(
            "About PyMappr",
            f"PyMappr {__version__}\n\n"
            "Simple mapping software: plot point data on a world map.\n\n"
            "Map data \N{COPYRIGHT SIGN} Natural Earth (public domain),\n"
            "naturalearthdata.com\n\n"
            + "\n\n".join(layer.credit for layer in EXTRA_LAYERS),
            parent=self.root)

    def on_whats_new(self) -> None:
        """The latest changes, from the Help menu."""
        self.show_whats_new(whats_new.latest())

    def show_whats_new(self, notes) -> None:
        if self._whats_new is not None and self._whats_new.winfo_exists():
            self._whats_new.destroy()       # one window, not a pile
        self._whats_new = WhatsNewDialog(self.root, notes)

    def on_open_kofi(self) -> None:
        webbrowser.open(updates.KOFI_URL)

    def kofi_dismissed(self) -> bool:
        return projects.kofi_dismissed()

    def on_dismiss_kofi(self) -> None:
        """Remember that the panel's Ko-fi button was hidden (the Help menu
        entry stays)."""
        projects.set_kofi_dismissed(True)

    # -------------------------------------------------------------- updates

    def _auto_update_check(self) -> None:
        updates.check_daily_async(
            lambda version: self.root.after(0, self._offer_update, version))

    def on_check_updates(self) -> None:
        """Manual check (Help menu / panel button): always reports a result."""
        self.set_status("Checking for updates\N{HORIZONTAL ELLIPSIS}")

        def worker() -> None:
            try:
                newer = updates.check_now()
            except Exception as exc:  # noqa: BLE001 - report any failure
                self.root.after(0, self._update_check_failed, str(exc))
                return
            self.root.after(0, self._update_check_done, newer)

        threading.Thread(target=worker, daemon=True).start()

    def _update_check_done(self, newer: str | None) -> None:
        self.set_status("Ready.")
        if newer:
            self._offer_update(newer)
        else:
            messagebox.showinfo(
                "Check for updates",
                f"PyMappr {__version__} is up to date.", parent=self.root)

    def _update_check_failed(self, error: str) -> None:
        self.set_status("Ready.")
        messagebox.showwarning(
            "Check for updates",
            f"Could not check for updates:\n{error}", parent=self.root)

    def _offer_update(self, version: str) -> None:
        if messagebox.askyesno(
                "Update available",
                f"PyMappr {version} is available (you have {__version__})."
                "\n\nOpen the releases page to download it?",
                parent=self.root):
            webbrowser.open(updates.RELEASES_URL)

    def set_status(self, text: str) -> None:
        self.status.config(text=text)

    def _busy(self, on: bool) -> None:
        self.root.config(cursor="watch" if on else "")
        self.root.update_idletasks()

def saved_appearance(settings: dict) -> str:
    """The stored appearance; following the system until one is picked."""
    stored = settings.get("theme")
    return stored if stored in theme.APPEARANCES else "auto"


def main() -> int:
    store = LayerStore()
    error = store.check_data()
    root = tk.Tk()
    theme.apply(root, saved_appearance(projects.load_settings()))
    if error:
        root.withdraw()
        messagebox.showerror("PyMappr - missing map data", error)
        return 1
    # Asked before the app starts, as it leaves files that show it was used.
    notes = whats_new.after_update()
    app = PyMapprApp(root, store)
    if notes:
        root.after(500, app.show_whats_new, notes)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
