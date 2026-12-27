"""Applying the look, and dressing what ttk styles cannot reach."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from pymappr.ui.theme.palette import DARK, LIGHT, Palette, aqua_palette
from pymappr.ui.theme.styles import (ThemeBuilder, button_styles,
                                     label_styles)
from pymappr.ui.theme.system import system_is_dark

# The prefix of the styles for widgets sitting on a card (a group box).
CARD = "Card."
_THEMES = {"light": "pymappr-light", "dark": "pymappr-dark"}
_PALETTES = {"light": LIGHT, "dark": DARK}
# The nearest thing to macOS's own typeface that may be installed. Without
# one, Tk's default stands.
_FAMILIES = ("SF Pro Text", "Inter", "Inter Variable",
             "Segoe UI Variable Text", "Segoe UI", "Adwaita Sans")
_CARDABLE = {"TFrame", "TLabel", "TButton", "TCheckbutton", "TRadiobutton",
             "TEntry", "TCombobox", "TSpinbox", "TScale", "TScrollbar",
             "Treeview"}


class _State:
    """The look in use. There is one app, so one of these."""

    appearance = "light"
    mode = "light"
    palette = LIGHT
    scale = 1.0


def is_aqua(widget: tk.Misc) -> bool:
    return widget.tk.call("tk", "windowingsystem") == "aqua"


def appearance() -> str:
    """What was asked for: "auto", "light" or "dark"."""
    return _State.appearance


def current_mode() -> str:
    """The appearance on show, "light" or "dark"."""
    return _State.mode


def colors() -> Palette:
    return _State.palette


def px(size: float) -> int:
    """*size* on the screen in use, given for a 96-DPI one (on macOS, in
    points, which Tk scales itself)."""
    return round(size * _State.scale)


# ------------------------------------------------------------------- apply

def apply(root: tk.Tk, wanted: str = "auto") -> str:
    """Show the whole app in the *wanted* appearance ("auto", "light" or
    "dark") and return the one now on show."""
    aqua = is_aqua(root)
    _State.appearance = wanted
    if wanted in _PALETTES:
        mode = wanted
    else:
        mode = "dark" if system_is_dark() else "light"
    _State.mode = mode
    _State.scale = 1.0 if aqua else _screen_scale(root)
    _make_fonts(root, aqua)
    if aqua:
        _State.palette = aqua_palette(
            _PALETTES[mode], lambda name: _knows_color(root, name))
        style = ttk.Style(root)
        for name, options in {**label_styles(_State.palette),
                              **button_styles()}.items():
            style.configure(name, **options)
        style.configure("TLabelframe.Label", font="PyMapprHeadline")
        style.configure("Untitled.TLabelframe.Label", font="PyMapprNone")
    else:
        _State.palette = _PALETTES[mode]
        _use_drawn_theme(root, mode)
    _set_defaults(root)
    dress(root)
    return mode


def _screen_scale(root: tk.Tk) -> float:
    """Quarter steps, never below 1, so shapes land on whole pixels."""
    return max(round(root.winfo_fpixels("1i") / 96 * 4) / 4, 1.0)


def _knows_color(root: tk.Tk, name: str) -> bool:
    try:
        root.winfo_rgb(name)
    except tk.TclError:
        return False
    return True


def _use_drawn_theme(root: tk.Tk, mode: str) -> None:
    style = ttk.Style(root)
    name = _THEMES[mode]
    if name not in style.theme_names():
        builder = ThemeBuilder(root, name, _PALETTES[mode], px)
        builder.build()
        # A theme's pictures have to live as long as its interpreter.
        root._pymappr_themes = [*getattr(root, "_pymappr_themes", []),
                                builder]
    style.theme_use(name)


def _make_fonts(root: tk.Tk, aqua: bool) -> None:
    """macOS's text styles: body 13, headline 13 bold, captions 11."""
    default = tkfont.nametofont("TkDefaultFont", root=root)
    if not aqua:
        installed = set(tkfont.families(root))
        family = next((name for name in _FAMILIES if name in installed), None)
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont",
                     "TkHeadingFont", "TkCaptionFont", "TkTooltipFont"):
            options = {"size": -px(11 if name == "TkTooltipFont" else 13)}
            if family:
                options["family"] = family
            tkfont.nametofont(name, root=root).configure(**options)
        tkfont.nametofont("TkFixedFont", root=root).configure(size=-px(12))
    body = default.actual()
    # Negative sizes are pixels; actual() reports what was asked for.
    small = -px(11) if not aqua else 11
    existing = set(tkfont.names(root))
    for name, options in (
            ("PyMapprHeadline", {"weight": "bold",
                                 "size": default.cget("size")}),
            ("PyMapprSmall", {"weight": "normal", "size": small}),
            ("PyMapprBold", {"weight": "bold", "size": default.cget("size")}),
            ("PyMapprNone", {"size": -1}),
            ("PyMapprItalic", {"slant": "italic",
                               "size": default.cget("size")}),
            ("PyMapprUnderline", {"underline": True,
                                  "size": default.cget("size")})):
        options = {"family": body["family"], **options}
        if name in existing:
            tkfont.nametofont(name, root=root).configure(**options)
        else:
            root.tk.call("font", "create", name,
                         *(item for key, value in options.items()
                           for item in (f"-{key}", value)))


def _set_defaults(root: tk.Tk) -> None:
    """The option database, for what is made later by code of Tk's own:
    combo box lists, and the plain tk dialogs of Linux."""
    # On macOS scrolling over a pop-up button moves the page. In ttk it
    # changes the choice, which is easily done without noticing.
    for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        for widget_class in ("TCombobox", "TSpinbox"):
            root.unbind_class(widget_class, sequence)
    if is_aqua(root):
        return
    p = _State.palette
    # Tk's colour picker marks its sliders in black, so a dark one is
    # grey rather than near-black.
    picker = p.window if _State.mode == "light" else p.control
    for pattern, value in (
            ("*TCombobox*Listbox.background", p.field),
            ("*TCombobox*Listbox.foreground", p.text),
            ("*TCombobox*Listbox.selectBackground", p.accent),
            ("*TCombobox*Listbox.selectForeground", p.on_accent),
            ("*TCombobox*Listbox.font", "TkDefaultFont"),
            ("*Dialog*background", p.window),
            ("*Dialog*foreground", p.text),
            ("*__tk__color*background", picker),
            ("*__tk__color*foreground", p.text),
            ("*__tk__color*Entry.background", p.field)):
        root.option_add(pattern, value)


# ----------------------------------------------------------- the windows

def _set_window_appearance(window) -> None:
    """Hold one macOS window to light or dark, or let it follow the
    system."""
    name = {"light": "aqua", "dark": "darkaqua"}.get(_State.appearance,
                                                     "auto")
    try:
        window.update_idletasks()
        window.tk.call("::tk::unsupported::MacWindowStyle", "appearance",
                       window, name)
    except tk.TclError:
        pass  # macOS before 10.14 has the light appearance only


def _prepare_window(window: tk.Tk | tk.Toplevel) -> None:
    """Give a window the app's appearance. Its title bar follows on
    macOS and Windows; other systems draw their own."""
    if is_aqua(window):
        _set_window_appearance(window)
    elif sys.platform == "win32":
        _tint_windows_title_bar(window)


def _tint_windows_title_bar(window) -> None:
    """Dark title bars on Windows 10 (2004) and later."""
    try:
        import ctypes

        window.update_idletasks()
        handle = ctypes.windll.user32.GetParent(window.winfo_id())
        dark = ctypes.c_int(_State.mode == "dark")
        # 20 is DWMWA_USE_IMMERSIVE_DARK_MODE.
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            handle, 20, ctypes.byref(dark), ctypes.sizeof(dark))
    except (AttributeError, OSError, tk.TclError):
        pass


# ------------------------------------------------------------------- dress

def dress(widget: tk.Misc) -> None:
    """Put the look on *widget* and everything inside it. Safe to repeat:
    call it once a window or part of one is built, and after a switch."""
    # The card styles are the drawn themes' own. Under any other theme (as
    # before the first apply) a card is no different from the window.
    drawn = ttk.Style(widget).theme_use() in _THEMES.values()
    _dress(widget, drawn, _on_card(widget))


# Time O(d), space O(1): the widget is d deep.
def _on_card(widget) -> bool:
    parent = widget.master
    while parent is not None:
        if isinstance(parent, ttk.LabelFrame):
            return True
        if isinstance(parent, (tk.Toplevel, tk.Tk)):
            return False
        parent = parent.master
    return False


# Time O(w), space O(d): w widgets, nested d deep.
def _dress(widget, drawn: bool, card: bool) -> None:
    if isinstance(widget, (tk.Tk, tk.Toplevel)):
        card = False
        widget.configure(background=_State.palette.window)
        _prepare_window(widget)
    elif hasattr(widget, "restyle"):
        widget.restyle(card)
    elif isinstance(widget, ttk.Widget):
        if card and drawn:
            _use_card_style(widget)
        if isinstance(widget, ttk.Combobox) and not is_aqua(widget):
            _dress_combo_list(widget)
    else:
        _dress_plain(widget, is_aqua(widget), card)
    card = card or isinstance(widget, ttk.LabelFrame)
    for child in widget.winfo_children():
        _dress(child, drawn, card)


def _use_card_style(widget) -> None:
    name = str(widget.cget("style"))
    base = name or widget.winfo_class()
    if base.startswith(CARD) or (not name and base not in _CARDABLE):
        return
    widget.configure(style=CARD + base)


def _dress_combo_list(combo: ttk.Combobox) -> None:
    """A list that has already dropped down once keeps its old colours."""
    listbox = f"{combo}.popdown.f.l"
    if int(combo.tk.call("winfo", "exists", listbox)):
        p = _State.palette
        combo.tk.call(listbox, "configure", "-background", p.field,
                      "-foreground", p.text, "-selectbackground", p.accent,
                      "-selectforeground", p.on_accent)


def _dress_plain(widget, aqua: bool, card: bool) -> None:
    """Colour a plain tk widget."""
    p = _State.palette
    ground = p.card if card else p.window
    if isinstance(widget, tk.Menu):
        if not aqua:
            widget.configure(
                background=p.window, foreground=p.text, relief="flat",
                activebackground=p.accent, activeforeground=p.on_accent,
                disabledforeground=p.disabled, selectcolor=p.text,
                borderwidth=0, activeborderwidth=px(2))
    elif isinstance(widget, (tk.Text, tk.Listbox)):
        widget.configure(
            background=p.field, foreground=p.text, relief="flat",
            borderwidth=0, highlightthickness=1,
            highlightbackground=p.field_border, highlightcolor=p.accent)
        if not aqua:
            widget.configure(selectbackground=p.accent,
                             selectforeground=p.on_accent)
        if isinstance(widget, tk.Text):
            widget.configure(insertbackground=p.text, padx=px(8), pady=px(6))
    elif isinstance(widget, (tk.Canvas, tk.Frame)):
        widget.configure(background=ground)
