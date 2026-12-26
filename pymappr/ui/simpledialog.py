"""``tkinter.simpledialog.askstring`` in the app's own look (Tk's is made
of plain grey widgets that know no dark mode)."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from pymappr.ui import theme
from pymappr.ui.dialog import Dialog

__all__ = ["askstring"]


class _StringDialog(Dialog):
    def __init__(self, master, title: str, prompt: str, initial: str):
        super().__init__(master, title)
        self.result: str | None = None
        ttk.Label(self.body, text=prompt).pack(anchor="w")
        self._var = tk.StringVar(self, value=initial)
        self.entry = ttk.Entry(self.body, textvariable=self._var, width=36)
        self.entry.pack(fill="x", pady=(theme.px(6), 0))
        self.buttons(default=("OK", self._accept),
                     cancel=("Cancel", self.destroy))
        self.bind("<Return>", lambda _e: self._accept())
        self.present()
        self.hold(self.entry)
        self.entry.select_range(0, "end")

    def _accept(self) -> None:
        self.result = self._var.get()
        self.destroy()


def askstring(title: str, prompt: str, *, parent,
              initialvalue: str = "") -> str | None:
    """Ask for a line of text; None when cancelled."""
    dialog = _StringDialog(parent, title, prompt, initialvalue or "")
    parent.wait_window(dialog)
    return dialog.result
