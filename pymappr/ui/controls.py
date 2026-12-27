"""The controls macOS has and ttk lacks: toolbar items, a segmented tab
view, colour wells, and a few arrangements of ordinary widgets.

Each canvas-drawn control has ``restyle(card)``, which
:func:`pymappr.ui.theme.dress` calls when the look is set or switched.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import colorchooser, ttk
from tkinter import font as tkfont

from pymappr.ui import icons, theme
from pymappr.ui.theme.images import Sketch
from pymappr.ui.tooltip import Tooltip


class Drawn(tk.Canvas):
    """A canvas-drawn control: tracks the pointer and the focus, and
    redraws itself when either changes."""

    def __init__(self, master, width: int, height: int, **options):
        super().__init__(master, width=width, height=height,
                         highlightthickness=0, borderwidth=0, **options)
        self._aqua = theme.is_aqua(self)
        self._card = False
        self._over = False
        self._down = False
        self._photos: list = []
        self.bind("<Enter>", lambda _e: self._track(over=True))
        self.bind("<Leave>", lambda _e: self._track(over=False))
        self.bind("<FocusIn>", lambda _e: self.redraw())
        self.bind("<FocusOut>", lambda _e: self.redraw())
        self.bind("<Configure>", lambda _e: self.redraw())

    def _track(self, over: bool | None = None,
               down: bool | None = None) -> None:
        if over is not None:
            self._over = over
        if down is not None:
            self._down = down
        self.redraw()

    def on_click(self, command) -> None:
        """Call *command* for a press and release both on this control;
        dragging off it before letting go cancels."""
        def release(event) -> None:
            inside = (0 <= event.x < self.winfo_width()
                      and 0 <= event.y < self.winfo_height())
            was_down = self._down
            self._track(down=False)
            if was_down and inside:
                command()

        self.bind("<ButtonPress-1>", lambda _e: self._track(down=True))
        self.bind("<ButtonRelease-1>", release)

    def restyle(self, card: bool) -> None:
        self._card = card
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        self._photos = []
        p = theme.colors()
        self.configure(background=p.card if self._card else p.window)
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 1:     # not on screen yet
            width, height = int(self["width"]), int(self["height"])
        self.paint(p, width, height)

    def paint(self, p, width: int, height: int) -> None:
        raise NotImplementedError

    def _has_focus(self) -> bool:
        try:
            return self.focus_get() is self
        except (KeyError, tk.TclError):
            return False     # the focus is in a window Tk itself made

    def _box(self, x0, y0, x1, y1, radius, fill, border=None) -> None:
        """A rounded box, smooth on every platform."""
        if self._aqua:
            r = min(radius, (x1 - x0) / 2, (y1 - y0) / 2)
            points = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r,
                      x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1,
                      x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
            # Doubling a straight side's ends keeps it straight.
            doubled = []
            for i in range(0, len(points), 2):
                pair = points[i:i + 2]
                corner = (pair[0] in (x0, x1)) and (pair[1] in (y0, y1))
                doubled += pair if corner else pair * 2
            self.create_polygon(doubled, smooth=True, fill=fill,
                                outline=border or fill)
            return
        width, height = round(x1 - x0), round(y1 - y0)
        sketch = Sketch(width, height)
        if border:
            sketch.framed(0, 0, width, height, radius, fill, border,
                          max(theme.px(1), 1))
        else:
            sketch.rounded(0, 0, width, height, radius, fill)
        photo = sketch.photo(self)
        self._photos.append(photo)
        self.create_image(x0, y0, image=photo, anchor="nw")


# ----------------------------------------------------------------- toolbar

class ToolItem(Drawn):
    """A toolbar item: an icon over its label, as in Keynote and Numbers.

    *checked* items (a tool, the inspector) stay highlighted while on; the
    caller sets that with :meth:`set_checked`.
    """

    def __init__(self, master, icon: str, label: str, command,
                 tooltip: str = ""):
        font = tkfont.nametofont("TkDefaultFont", root=master)
        text = tkfont.Font(root=master, name="PyMapprSmall", exists=True) \
            if "PyMapprSmall" in tkfont.names(master) else font
        width = max(text.measure(label) + theme.px(14), theme.px(48))
        super().__init__(master, width, theme.px(46), takefocus=1)
        self.icon, self.label, self.command = icon, label, command
        self._font = text
        self._checked = False
        self._enabled = True
        self.on_click(self.invoke)
        for key in ("<space>", "<Return>"):
            self.bind(key, lambda _e: self.invoke())
        if tooltip:
            Tooltip(self, tooltip)

    def invoke(self) -> None:
        if self._enabled:
            self.command()

    def set_icon(self, icon: str) -> None:
        if icon != self.icon:
            self.icon = icon
            self.redraw()

    def set_checked(self, on: bool) -> None:
        if on != self._checked:
            self._checked = on
            self.redraw()

    def set_enabled(self, on: bool) -> None:
        if on != self._enabled:
            self._enabled = on
            self.configure(takefocus=int(on))
            self.redraw()

    def paint(self, p, width, height) -> None:
        px = theme.px
        if self._enabled and (self._down and self._over):
            back = p.pressed
        elif self._checked or (self._enabled and self._over):
            back = p.hover if not self._checked else p.track
        else:
            back = None
        focused = self._has_focus()
        if back or focused:
            self._box(1, 1, width - 1, height - 1, px(8), back or p.window,
                      p.accent if focused else None)
        color = (p.disabled if not self._enabled
                 else p.accent if self._checked else p.text)
        size = px(20)
        photo = icons.draw(self, self.icon, color, (width - size) // 2,
                           px(6), size, self._aqua)
        if photo is not None:
            self._photos.append(photo)
        self.create_text(width / 2, px(36), text=self.label, fill=color
                         if not self._enabled or self._checked
                         else p.secondary, font=self._font)


# --------------------------------------------------------------- tab view

class SegmentedControl(Drawn):
    """One choice from a few, as a row of equal segments."""

    def __init__(self, master, command):
        super().__init__(master, theme.px(280), theme.px(28), takefocus=1)
        self.titles: list[str] = []
        self.selected = 0
        self._command = command
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<Left>", lambda _e: self._step(-1))
        self.bind("<Right>", lambda _e: self._step(1))

    def add(self, title: str) -> None:
        self.titles.append(title)
        self.redraw()

    def _press(self, event) -> None:
        if self.titles:
            index = int(event.x / max(self.winfo_width(), 1)
                        * len(self.titles))
            self._command(min(max(index, 0), len(self.titles) - 1))

    def _step(self, by: int) -> None:
        if self.titles:
            self._command(min(max(self.selected + by, 0),
                              len(self.titles) - 1))

    def select(self, index: int) -> None:
        self.selected = index
        self.redraw()

    def paint(self, p, width, height) -> None:
        if not self.titles:
            return
        px = theme.px
        self._box(0, 0, width, height, px(8), p.track,
                  p.accent if self._has_focus() else None)
        each = width / len(self.titles)
        left = round(self.selected * each)
        self._box(left + px(2), px(2), round(left + each) - px(2),
                  height - px(2), px(6), p.segment, p.field_border)
        for index, title in enumerate(self.titles):
            self.create_text(
                (index + 0.5) * each, height / 2, text=title, fill=p.text,
                font="TkDefaultFont")


class TabView(ttk.Frame):
    """Pages under a segmented control. It answers the ``ttk.Notebook``
    calls the app makes (add, tabs, tab, index, select)."""

    def __init__(self, master):
        super().__init__(master)
        self._pages: list[tuple[str, tk.Widget]] = []
        self._shown: int | None = None
        self.control = SegmentedControl(self, self.select)
        self.control.pack(fill="x", padx=theme.px(12),
                          pady=(theme.px(12), theme.px(6)))

    def add(self, page: tk.Widget, text: str) -> None:
        self._pages.append((text, page))
        self.control.add(text)
        if self._shown is None:
            self.select(0)

    def tabs(self) -> tuple[str, ...]:
        return tuple(str(page) for _text, page in self._pages)

    def index(self, tab) -> int:
        """The position of *tab*, or how many there are for "end"."""
        if tab == "end":
            return len(self._pages)
        if isinstance(tab, int):
            return tab
        return self.tabs().index(str(tab))

    def tab(self, tab, _option: str = "text") -> str:
        return self._pages[self.index(tab)][0]

    def select(self, tab=None) -> str | None:
        """Show *tab*, or name the page on show."""
        if tab is None:
            return None if self._shown is None else self.tabs()[self._shown]
        index = self.index(tab)
        if index != self._shown:
            if self._shown is not None:
                self._pages[self._shown][1].pack_forget()
            self._pages[index][1].pack(fill="both", expand=True)
            self._shown = index
            self.control.select(index)
        return None


# ------------------------------------------------------------- colour well

class ColorWell(Drawn):
    """A swatch that opens the system's colour picker.

    *command(color)* is called with the hex colour the user picked;
    setting ``color`` from code only repaints.
    """

    def __init__(self, master, color: str, command, title: str = "Color"):
        super().__init__(master, theme.px(44), theme.px(22), takefocus=1)
        self._color = color or "#ffffff"
        self._command = command
        self._title = title
        self.on_click(self.pick)
        for key in ("<space>", "<Return>"):
            self.bind(key, self._on_key)

    def _on_key(self, _event) -> str:
        self.pick()
        return "break"     # Return would also press the default button

    @property
    def color(self) -> str:
        return self._color

    @color.setter
    def color(self, value: str) -> None:
        self._color = value or "#ffffff"
        self.redraw()

    def pick(self) -> None:
        _rgb, chosen = colorchooser.askcolor(
            color=self._color, parent=self, title=self._title)
        if chosen:
            self.color = chosen
            self._command(chosen)

    def paint(self, p, width, height) -> None:
        self._box(1, 1, width - 1, height - 1, theme.px(5), self._color,
                  p.accent if self._has_focus() or self._over
                  else theme.colors().thumb)


# ------------------------------------------------------------ arrangements

class ScrollArea(ttk.Frame):
    """A vertically scrolling page; put widgets in ``body``. Its scroll
    bar shows only when there is something to scroll to.

    With *column*, a page wide enough for several columns of that width
    sets what is packed in ``body`` out in them, in order: down the first,
    then down the next."""

    def __init__(self, master, width: int, height: int | None = None,
                 column: int | None = None):
        super().__init__(master)
        self._column = column
        self._columns: list[ttk.Frame] = []
        # What is packed in the body and how, once it has been in columns.
        self._packed: list[tuple[tk.Widget, dict]] = []
        self.canvas = tk.Canvas(
            self, width=width, highlightthickness=0, borderwidth=0,
            yscrollincrement=theme.px(8),
            **({} if height is None else {"height": height}))
        self._bar = ttk.Scrollbar(self, orient="vertical",
                                  command=self.canvas.yview)
        self.body = ttk.Frame(self.canvas)
        self._window = self.canvas.create_window((0, 0), window=self.body,
                                                 anchor="nw")
        self.canvas.configure(yscrollcommand=self._on_view)
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self._bar.grid(row=0, column=1, sticky="ns")
        self.body.bind("<Configure>", lambda _e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<Enter>", self._grab_wheel)
        self.canvas.bind("<Leave>", self._release_wheel)
        # Closed with the pointer inside, it is never left.
        self.canvas.bind("<Destroy>", self._release_wheel)
        self._scrolls = True

    def _on_resize(self, event) -> None:
        self.canvas.itemconfigure(self._window, width=event.width)
        if self._column:
            self._set_columns(max(event.width // self._column, 1))

    # Time O(k log h + c), space O(k + c): k widgets, h their height together,
    # c columns. O(1) while the number of columns stays as it is.
    def _set_columns(self, count: int) -> None:
        if count == max(len(self._columns), 1):
            return
        if not self._packed:
            for widget in self.body.pack_slaves():
                options = widget.pack_info()
                del options["in"]
                self._packed.append((widget, options))
        # Measured before they are taken out, and the old columns emptied
        # before they go: a frame takes only one of pack and grid at a time.
        heights = [widget.winfo_reqheight() for widget, _ in self._packed]
        for widget, _options in self._packed:
            widget.pack_forget()
        for index, column in enumerate(self._columns):
            self.body.columnconfigure(index, weight=0, uniform="")
            column.destroy()
        self._columns = []
        if count > 1:
            for index in range(count):
                column = ttk.Frame(self.body)
                column.lower()      # under the widgets packed in it
                column.grid(row=0, column=index, sticky="new")
                self.body.columnconfigure(index, weight=1, uniform="columns")
                self._columns.append(column)
        places = (even_columns(heights, count) if count > 1
                  else [0] * len(heights))
        for (widget, options), place in zip(self._packed, places):
            widget.pack(in_=self._columns[place] if count > 1 else self.body,
                        **options)

    def _on_view(self, first: str, last: str) -> None:
        self._bar.set(first, last)
        self._scrolls = float(first) > 0 or float(last) < 1
        # Hidden by drawing it empty: taking it away would change the
        # page's width, and so its height, and could flicker for ever.
        self._bar.state(["!disabled" if self._scrolls else "disabled"])

    def _on_wheel(self, event) -> None:
        if self._scrolls and not _scrolls_itself(event.widget):
            self.canvas.yview_scroll(wheel_steps(event) * 4, "units")

    # The area under the pointer, which has the wheel.
    _owner: ScrollArea | None = None

    def _grab_wheel(self, _event) -> None:
        ScrollArea._owner = self
        for sequence in WHEEL:
            self.canvas.bind_all(sequence, self._on_wheel)

    def _release_wheel(self, _event) -> None:
        if ScrollArea._owner is not self:
            return
        ScrollArea._owner = None
        for sequence in WHEEL:
            self.canvas.unbind_all(sequence)


# Time O(k log h), space O(k): k heights that come to h together.
def even_columns(heights: list[int], count: int) -> list[int]:
    """The column each of *heights* goes in, to keep their order and make
    the tallest of *count* columns as short as it can be. None is left empty
    while there is something to put in it."""
    def fill(limit: int) -> list[int]:
        places, column, used = [], 0, 0
        for index, height in enumerate(heights):
            left = len(heights) - index
            if index and (used + height > limit
                          or left < count - column):
                column, used = column + 1, 0
            used += height
            places.append(column)
        return places

    low, high = max(heights, default=0), sum(heights)
    while low < high:
        middle = (low + high) // 2
        if fill(middle)[-1] < count:
            high = middle
        else:
            low = middle + 1
    return fill(low)


def hide_when_idle(bar: ttk.Scrollbar, **pack):
    """A ``scrollcommand`` that shows *bar* only while there is something
    to scroll to. For lists, whose content does not reflow with it."""
    def on_view(first: str, last: str) -> None:
        bar.set(first, last)
        if float(first) > 0 or float(last) < 1:
            bar.pack(**pack)
        else:
            bar.pack_forget()

    return on_view


WHEEL = ("<MouseWheel>", "<Button-4>", "<Button-5>")


def _scrolls_itself(widget) -> bool:
    """Whether the wheel over *widget* is the widget's own to use: a list
    with more to show, or a combo box's list (which Tk made, so it comes
    as a name)."""
    if isinstance(widget, str):
        return True
    return (isinstance(widget, (tk.Listbox, tk.Text, ttk.Treeview))
            and tuple(widget.yview()) != (0.0, 1.0))


def wheel_steps(event) -> int:
    """Which way a wheel event scrolls: 1 is down, -1 up."""
    return -1 if (event.num == 4 or event.delta > 0) else 1


def note(parent, text: str = "", style: str = "Secondary.TLabel",
         **pack) -> ttk.Label:
    """Small grey help text that wraps to the width it is given."""
    label = ttk.Label(parent, text=text, style=style, justify="left",
                      wraplength=theme.px(240))
    label.bind("<Configure>",
               lambda e: label.configure(wraplength=max(e.width, 1)))
    label.pack(**{"fill": "x", "pady": (theme.px(2), 0), **pack})
    return label


def group(parent, title: str = "", **pack) -> ttk.LabelFrame:
    """A group box, with its title above it."""
    frame = ttk.LabelFrame(parent, text=title,
                           style="" if title else "Untitled.TLabelframe",
                           padding=(theme.px(12), theme.px(8)))
    frame.pack(**{"fill": "x", "padx": theme.px(12),
                  "pady": (theme.px(6), theme.px(10)), **pack})
    return frame


def form_row(parent, label: str, pady: int = 3) -> ttk.Frame:
    """A row with *label* at its left; pack its control to the right."""
    row = ttk.Frame(parent)
    row.pack(fill="x", pady=theme.px(pady))
    ttk.Label(row, text=label).pack(side="left", padx=(0, theme.px(8)))
    return row


def button_row(parent, *buttons, **pack) -> list[ttk.Button]:
    """Equal buttons side by side: (title, command) each."""
    row = ttk.Frame(parent)
    row.pack(**{"fill": "x", "pady": theme.px(3), **pack})
    made = []
    for column, (title, command) in enumerate(buttons):
        row.columnconfigure(column, weight=1, uniform="buttons"
                            if len(buttons) == 2 else "")
        button = ttk.Button(row, text=title, command=command)
        button.grid(row=0, column=column, sticky="ew",
                    padx=(theme.px(6) if column else 0, 0))
        made.append(button)
    return made
