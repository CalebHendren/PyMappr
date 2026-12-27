"""The menu bar, its shortcuts, and macOS's application menu.

macOS keeps About, updates and Quit in the application menu, and uses
Command where the others use Ctrl. Two shortcuts differ there because the
system owns them: Command-M minimizes and Command-P prints, so Enter
Points and Projects take Shift with their letter.
"""

from __future__ import annotations

import tkinter as tk

from pymappr.ui import theme

MORE = "\N{HORIZONTAL ELLIPSIS}"


class Menus:
    """Builds the menus of *app* (a ``PyMapprApp``) onto its window."""

    def __init__(self, app):
        self.app = app
        self.root = app.root
        self.aqua = theme.is_aqua(self.root)
        self.bar = tk.Menu(self.root, tearoff=0)
        if self.aqua:
            self._application_menu()
        self._file_menu()
        self._edit_menu()
        self._view_menu()
        if self.aqua:
            # Tk fills these two in: Minimize and Zoom, and the search box.
            self.bar.add_cascade(label="Window",
                                 menu=tk.Menu(self.bar, name="window"))
        self._help_menu()
        self.root.config(menu=self.bar)

    # ------------------------------------------------------------- helpers

    def _menu(self, label: str, **options) -> tk.Menu:
        menu = tk.Menu(self.bar, tearoff=0, **options)
        self.bar.add_cascade(label=label, menu=menu)
        return menu

    def _shortcut(self, key: str, shift: bool = False) -> str:
        """The shortcut as the menu shows it: Tk turns "Command-S" into
        its symbols on macOS."""
        if self.aqua:
            return ("Shift-" if shift else "") + f"Command-{key}"
        return "Ctrl+" + ("Shift+" if shift else "") + key

    def _bind(self, key: str, command, shift: bool = False) -> None:
        modifier = "Command" if self.aqua else "Control"
        # With Shift held, Tk reports the capital letter.
        key = key.upper() if shift else key
        self.root.bind(
            f"<{modifier}-{'Shift-' if shift else ''}{key}>",
            lambda _e: command())

    def _add(self, menu: tk.Menu, label: str, command, key: str = "",
             shift: bool = False) -> None:
        options = {}
        if key:
            options["accelerator"] = self._shortcut(key, shift)
            self._bind(key.lower(), command, shift)
        menu.add_command(label=label, command=command, **options)

    # --------------------------------------------------------------- menus

    def _application_menu(self) -> None:
        app = self.app
        menu = tk.Menu(self.bar, name="apple", tearoff=0)
        self.bar.add_cascade(menu=menu)
        menu.add_command(label="About PyMappr", command=app._about)
        menu.add_command(label=f"Check for Updates{MORE}",
                         command=app.on_check_updates)
        menu.add_separator()
        # Quit saves the session, as closing the window does. Without
        # this Tk just exits.
        self.root.createcommand("::tk::mac::Quit", app.on_exit)
        self.root.createcommand("::tk::mac::ReopenApplication",
                                self.root.deiconify)

    def _file_menu(self) -> None:
        app, menu = self.app, self._menu("File")
        mac = self.aqua
        self._add(menu, "New Project", app.on_new_project, "N")
        self._add(menu, f"Projects{MORE}", app.on_projects,
                  "O" if mac else "P", shift=mac)
        menu.add_separator()
        self._add(menu, "Save Project", app.on_save_project, "S")
        self._add(menu, f"Save Project As{MORE}", app.on_save_project_as,
                  "S", shift=True)
        menu.add_separator()
        self._add(menu, f"Import Project{MORE}", app.on_import_project)
        self._add(menu, f"Export Project{MORE}", app.on_export_project)
        self._add(menu, f"Set Projects Folder{MORE}",
                  app.on_set_projects_folder)
        menu.add_separator()
        self._add(menu, f"Add Data File{MORE}", app.on_add_file, "O")
        self._add(menu, f"Enter Points{MORE}", app.on_manual_entry, "M",
                  shift=mac)
        menu.add_separator()
        self._add(menu, f"Save Map As{MORE}", app.on_save_image, "E")
        self._add(menu, f"Export Map as Code (Python/R){MORE}",
                  app.on_export_code)
        menu.add_separator()
        if mac:
            self._add(menu, "Close Window", app.on_exit, "W")
        else:
            self._add(menu, "Exit", app.on_exit)

    def _edit_menu(self) -> None:
        """What text boxes already do, where people look for it. Tk's own
        bindings answer the shortcuts."""
        menu = self._menu("Edit")
        for label, event, key in (("Cut", "<<Cut>>", "X"),
                                  ("Copy", "<<Copy>>", "C"),
                                  ("Paste", "<<Paste>>", "V"),
                                  ("Select All", "<<SelectAll>>", "A")):
            if label == "Select All":
                menu.add_separator()
            menu.add_command(
                label=label, accelerator=self._shortcut(key),
                command=lambda name=event: self._send(name))
        if self.root.tk.call("tk", "windowingsystem") == "x11":
            # Tk on X11 has Ctrl+A go to the start of the line, as Emacs
            # does. Everywhere else, and in every Linux desktop's own
            # apps, it selects all.
            for widget_class in ("TEntry", "TCombobox", "TSpinbox", "Text"):
                self.root.bind_class(widget_class, "<Control-a>", _select_all)

    def _send(self, event: str) -> None:
        focused = self.root.focus_get()
        if focused is None:
            return
        focused.event_generate(event)
        if event in ("<<Cut>>", "<<Paste>>"):
            # The settings' text boxes take a change when a key comes up.
            focused.event_generate("<KeyRelease>")

    def _view_menu(self) -> None:
        app, menu = self.app, self._menu("View")
        self._view = menu
        self._add(menu, "Zoom In", lambda: app.zoom_step(1.3))
        menu.entryconfigure("end", accelerator=self._shortcut("+"))
        self._add(menu, "Zoom Out", lambda: app.zoom_step(1 / 1.3))
        menu.entryconfigure("end", accelerator=self._shortcut("-"))
        for key in ("plus", "equal", "KP_Add"):
            self._bind(key, lambda: app.zoom_step(1.3))
        for key in ("minus", "KP_Subtract"):
            self._bind(key, lambda: app.zoom_step(1 / 1.3))
        menu.add_separator()
        self._add(menu, "Home View", app.toolbar.home)
        self._add(menu, "Previous View", app.toolbar.back)
        self._add(menu, "Next View", app.toolbar.forward)
        self._add(menu, "Pan Tool", app.toolbar.pan)
        self._add(menu, "Zoom to Area Tool", app.toolbar.zoom)
        menu.add_separator()
        self._add(menu, "Hide Inspector", app.toggle_inspector, "I",
                  shift=True)
        self._inspector_index = menu.index("end")
        side = tk.Menu(menu, tearoff=0)
        for value, label in (("left", "Left"), ("right", "Right"),
                             ("bottom", "Bottom")):
            side.add_radiobutton(
                label=label, value=value, variable=app._inspector_side,
                command=app.on_inspector_side)
        menu.add_cascade(label="Inspector Side", menu=side)
        appearance = tk.Menu(menu, tearoff=0)
        for value, label in (("auto", "Automatic"), ("light", "Light"),
                             ("dark", "Dark")):
            appearance.add_radiobutton(
                label=label, value=value, variable=app._appearance_var,
                command=app._apply_theme)
        menu.add_cascade(label="Appearance", menu=appearance)

    def set_inspector_shown(self, shown: bool) -> None:
        self._view.entryconfigure(
            self._inspector_index,
            label="Hide Inspector" if shown else "Show Inspector")

    def _help_menu(self) -> None:
        app = self.app
        menu = self._menu("Help", name="help")
        if not self.aqua:
            self._add(menu, "About PyMappr", app._about)
            self._add(menu, f"Check for Updates{MORE}", app.on_check_updates)
            menu.add_separator()
        self._add(menu, "What's New", app.on_whats_new)
        self._add(menu, "Support Me on Ko-fi", app.on_open_kofi)


def _select_all(event) -> str:
    event.widget.event_generate("<<SelectAll>>")
    return "break"


def build_menus(app) -> Menus:
    return Menus(app)
