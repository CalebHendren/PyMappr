"""The plain widgets every tab is built from: scrollable tabs,
sections, and labelled rows of combo boxes, spinboxes, entries and
colour wells."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from pymappr.ui import theme
from pymappr.ui.control_panel.tables import (PANEL_HEIGHT, PANEL_WIDTH,
                                             TYPING_PAUSE_MS)
from pymappr.ui.controls import (ColorWell, ScrollArea, button_row, form_row,
                                 group, note)


class WidgetsMixin:
    """Widget builders shared by every tab."""

    def _scroll_tab(self, title: str) -> ttk.Frame:
        """Add a tab wrapping a vertically scrollable frame."""
        width = theme.px(PANEL_WIDTH)
        area = ScrollArea(self.notebook, width=width,
                          height=theme.px(PANEL_HEIGHT), column=width)
        self.notebook.add(area, text=title)
        return area.body

    def _section(self, parent, title: str) -> ttk.LabelFrame:
        # The scroll bar, always there though not always seen, makes the
        # margin at the right.
        return group(parent, title, padx=(theme.px(12), 0))

    def _note(self, parent, text: str, **pack) -> ttk.Label:
        """Grey help text under the controls it explains."""
        return note(parent, text, **pack)

    def _combo_row(self, parent, label: str, var: tk.StringVar,
                   values, command, width: int = 14) -> ttk.Combobox:
        row = form_row(parent, label)
        box = ttk.Combobox(row, textvariable=var, state="readonly",
                           values=list(values), width=width)
        box.pack(side="right")
        box.bind("<<ComboboxSelected>>", lambda _e: command())
        return box

    def _check(self, parent, text: str, var: tk.BooleanVar, command) -> None:
        ttk.Checkbutton(parent, text=text, variable=var,
                        command=command).pack(anchor="w")

    def _collapsible(self, parent, title: str, expanded: bool = False):
        """A section that folds away, so a tab can carry many settings
        without becoming an endless scroll. ttk has no expander widget, so
        this is a header button that packs and forgets the body frame.

        Returns the body frame to put controls in.
        """
        outer = ttk.Frame(parent)
        outer.pack(fill="x", padx=(theme.px(12), 0), pady=(theme.px(2), 0))
        header = ttk.Button(outer, style="Disclosure.Toolbutton")
        header.pack(fill="x")
        body = group(outer, padx=0)
        state = {"open": bool(expanded)}

        def render() -> None:
            arrow = ("\N{BLACK DOWN-POINTING SMALL TRIANGLE}" if state["open"]
                     else "\N{BLACK RIGHT-POINTING SMALL TRIANGLE}")
            header.config(text=f"{arrow}  {title}")
            if state["open"]:
                body.pack(fill="x", pady=(theme.px(2), theme.px(8)))
            else:
                body.pack_forget()

        def toggle() -> None:
            state["open"] = not state["open"]
            render()

        header.config(command=toggle)
        render()
        return body

    def _shown_while(self, parent, var: tk.Variable, test=bool) -> ttk.Frame:
        """A frame for the controls that only matter while *test* holds of
        *var*'s value (the inset's settings while there is an inset). It
        takes no room the rest of the time."""
        place = ttk.Frame(parent)
        place.pack(fill="x")
        frame = ttk.Frame(place)

        def update(*_args) -> None:
            if not place.winfo_exists():
                return
            if test(var.get()):
                frame.pack(fill="x")
            else:
                frame.pack_forget()
                # An emptied frame keeps its last size unless told.
                place.configure(height=1)

        var.trace_add("write", update)
        update()
        return frame

    def _buttons(self, parent, *buttons, **pack) -> list[ttk.Button]:
        """Buttons side by side, each (title, command)."""
        return button_row(parent, *buttons, **pack)

    def _after_typing(self, command, delay_ms: int = TYPING_PAUSE_MS):
        """A key handler that calls *command* once typing pauses, rather
        than on every keystroke - each call redraws the map."""
        pending: list[str] = []

        def schedule(_event=None) -> None:
            if pending:
                self.after_cancel(pending.pop())
            pending.append(self.after(
                delay_ms, lambda: (pending.clear(), command())))

        return schedule

    def _spin_row(self, parent, label: str, var: tk.StringVar, from_, to,
                  increment, command, width: int = 6):
        """A labelled spinbox that reports at once on an arrow click and
        once typing pauses."""
        row = form_row(parent, label)
        spin = ttk.Spinbox(row, from_=from_, to=to, increment=increment,
                           width=width, textvariable=var, command=command)
        spin.pack(side="right")
        spin.bind("<KeyRelease>", self._after_typing(command))
        return spin

    def _entry_row(self, parent, label: str, var: tk.StringVar, command,
                   width: int = 14):
        row = form_row(parent, label)
        entry = ttk.Entry(row, textvariable=var, width=width)
        entry.pack(side="right")
        entry.bind("<KeyRelease>", self._after_typing(command))
        return entry

    def _color_row(self, parent, label: str, var: tk.StringVar, command):
        """A labelled colour well opening the system colour picker.

        The chosen colour lives in *var* as a hex string, so it saves and
        restores with everything else.
        """
        row = form_row(parent, label)
        def picked(color: str) -> None:
            var.set(color)
            command()

        well = ColorWell(row, var.get(), picked, title=label.rstrip(":"))
        well.pack(side="right")
        self._color_buttons[str(var)] = well
        return well

    def _named_combo(self, parent, label: str, var: tk.StringVar,
                     names: dict, command, width: int = 16):
        """A combo box over a display-name -> stored-value mapping."""
        return self._combo_row(parent, label, var, list(names), command,
                               width=width)
