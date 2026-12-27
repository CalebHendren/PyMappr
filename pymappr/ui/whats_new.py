"""The What's New window: the latest changes, a heading for each version."""

from __future__ import annotations

import webbrowser
from tkinter import ttk

from pymappr import updates
from pymappr.ui import theme
from pymappr.ui.dialog import Dialog


class WhatsNewDialog(Dialog):
    """Shows *notes*, a list of (version, lines). The app stays usable."""

    def __init__(self, master, notes):
        super().__init__(master, "What's New in PyMappr")
        for place, (version, lines) in enumerate(notes):
            ttk.Label(self.body, text=f"PyMappr {version}",
                      style="Headline.TLabel").pack(
                anchor="w", pady=(theme.px(14) if place else 0, theme.px(4)))
            for line in lines:
                row = ttk.Frame(self.body)
                row.pack(fill="x", pady=theme.px(2))
                ttk.Label(row, text="\N{BULLET}").pack(
                    side="left", anchor="n", padx=(0, theme.px(6)))
                ttk.Label(row, text=line, justify="left",
                          wraplength=theme.px(420)).pack(side="left",
                                                         anchor="w")
        self.buttons(default=("Done", self.destroy),
                     others=[("All Releases", self._releases)])
        self.bind("<Return>", lambda _e: self.destroy())
        self.present()
        self.focus_set()

    def _releases(self) -> None:
        webbrowser.open(updates.RELEASES_URL)
