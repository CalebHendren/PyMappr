"""What every dialog shares: margins, the button row, and its place over
the window it belongs to."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from pymappr.ui import theme

MARGIN = 20


class Dialog(tk.Toplevel):
    """Put widgets in ``body``, call :meth:`buttons`, then :meth:`present`
    last."""

    def __init__(self, master, title: str,
                 resizable: tuple[bool, bool] = (False, False)):
        super().__init__(master)
        self.title(title)
        self.transient(master)
        self.resizable(*resizable)
        outer = ttk.Frame(self, padding=theme.px(MARGIN))
        outer.pack(fill="both", expand=True)
        # Packed first, the buttons keep their room in a small window.
        self._foot = ttk.Frame(outer)
        self._foot.pack(side="bottom", fill="x")
        self.body = ttk.Frame(outer)
        self.body.pack(side="top", fill="both", expand=True)

    def buttons(self, default: tuple | None = None,
                cancel: tuple | None = None, others=()) -> ttk.Button | None:
        """The row of buttons, each (title, command). As on macOS the
        default one is rightmost, with Cancel beside it and any *others*
        at the left. Returns the default button."""
        self._foot.configure(padding=(0, theme.px(16), 0, 0))
        made = None
        if default:
            made = ttk.Button(self._foot, text=default[0],
                              command=default[1], default="active")
            if not theme.is_aqua(self):
                made.configure(style="Accent.TButton")
            made.pack(side="right")
        if cancel:
            ttk.Button(self._foot, text=cancel[0], command=cancel[1]).pack(
                side="right", padx=(0, theme.px(8) if default else 0))
        # With no Cancel there is nothing to undo, and Done closes.
        close = (cancel or default)[1]
        self.bind("<Escape>", lambda _e: close())
        self.bind("<Command-w>" if theme.is_aqua(self) else "<Control-w>",
                  lambda event: self._close_key(event, close))
        for title, command in others:
            ttk.Button(self._foot, text=title, command=command).pack(
                side="left", padx=(0, theme.px(8)))
        return made

    def _close_key(self, event, close) -> None:
        # On X11, Ctrl+W in a text box is Tk's Cut.
        if (self.tk.call("tk", "windowingsystem") == "x11"
                and isinstance(event.widget, (tk.Text, tk.Entry))):
            return
        close()

    def present(self) -> None:
        """Dress the finished dialog and place it over its parent: centred,
        in the upper third, where macOS puts an alert."""
        theme.dress(self)
        self.update_idletasks()
        parent = self.master.winfo_toplevel()
        if parent.winfo_viewable():
            width, height = self.winfo_reqwidth(), self.winfo_reqheight()
            x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
            # One bigger than its parent starts at the parent's corner. Not
            # at the screen's: with two screens, a window's coordinates may
            # well be negative.
            x, y = max(x, parent.winfo_rootx()), max(y, parent.winfo_rooty())
            self.geometry(f"+{x}+{y}")

    def hold(self, focus: tk.Misc | None = None) -> None:
        """Keep the app waiting for this dialog, with the keyboard in
        *focus*."""
        self.grab_set()
        if not self.winfo_viewable():
            self.wait_visibility()
        (focus or self).focus_set()
