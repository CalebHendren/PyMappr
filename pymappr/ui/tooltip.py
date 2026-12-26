"""A minimal hover tooltip for Tk widgets."""

from __future__ import annotations

import tkinter as tk

from pymappr.ui import theme

__all__ = ["Tooltip"]

_DELAY_MS = 500


class Tooltip:
    """Shows *text* in a small borderless window when the pointer rests on
    *widget*, and hides it when the pointer leaves or the widget is used."""

    def __init__(self, widget: tk.Widget, text: str) -> None:
        self.widget = widget
        self.text = text
        self._window: tk.Toplevel | None = None
        self._after_id: str | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._hide, add="+")

    def _schedule(self, _event=None) -> None:
        self._cancel()
        self._after_id = self.widget.after(_DELAY_MS, self._show)

    def _cancel(self) -> None:
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _show(self) -> None:
        self._after_id = None
        if self._window is not None:
            return
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        window = tk.Toplevel(self.widget)
        window.wm_overrideredirect(True)
        if theme.is_aqua(window):
            try:
                # Without this the tip takes the focus from the app.
                window.tk.call("::tk::unsupported::MacWindowStyle", "style",
                               window, "help", "noActivates")
            except tk.TclError:
                pass
        colors = theme.colors()
        window.configure(background=colors.separator)
        tk.Label(window, text=self.text, background=colors.card,
                 foreground=colors.text, font="TkTooltipFont", borderwidth=0,
                 padx=theme.px(6), pady=theme.px(3)).pack(padx=1, pady=1)
        # Kept inside the app's window, and so on the screen it is on.
        window.update_idletasks()
        app = self.widget.winfo_toplevel()
        x = min(x, app.winfo_rootx() + app.winfo_width()
                - window.winfo_reqwidth() - 4)
        window.wm_geometry(f"+{max(x, app.winfo_rootx())}+{y}")
        self._window = window

    def _hide(self, _event=None) -> None:
        self._cancel()
        if self._window is not None:
            try:
                self._window.destroy()
            except tk.TclError:
                pass
            self._window = None
