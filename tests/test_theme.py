"""Tests for the app's look: the appearance setting, the light and dark
themes, and the controls drawn to macOS's design.

Those that need a window skip wherever Tk cannot open a display. On macOS
the widgets are the system's own, so what is checked there is that nothing
fails and that the behaviour is the same.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest
from matplotlib.backend_bases import MouseEvent

from pymappr import app as app_module
from pymappr.app import PyMapprApp, saved_appearance
from pymappr.files import projects
from pymappr.geo.layers import LayerStore
from pymappr.ui import controls, simpledialog, theme
from pymappr.ui.controls import (ColorWell, ScrollArea, TabView, ToolItem,
                                 group, note, wheel_steps,
                                 even_columns)
from pymappr.ui.dialog import Dialog
from pymappr.ui.icons import ICONS
from pymappr.ui.theme import core, system
from pymappr.ui.theme.palette import DARK, LIGHT, aqua_palette


@pytest.fixture(scope="module")
def tk_root():
    """One Tk root for the whole module (see test_control_panel)."""
    try:
        root = tk.Tk()
    except tk.TclError as exc:                      # pragma: no cover
        pytest.skip(f"no Tk display: {exc}")
    root.withdraw()
    yield root
    root.destroy()


# ------------------------------------------------------------- the setting

@pytest.mark.parametrize("settings, expected", [
    ({}, "auto"), ({"theme": "light"}, "light"), ({"theme": "dark"}, "dark"),
    ({"theme": "auto"}, "auto"), ({"theme": "neon"}, "auto"),
    ({"theme": ["dark"]}, "auto")])
def test_the_appearance_follows_the_system_until_one_is_picked(
        settings, expected):
    assert saved_appearance(settings) == expected


@pytest.mark.parametrize("platform, printed, dark", [
    ("linux", "(<<uint32 1>>,)\n", True), ("linux", "(<<uint32 2>>,)\n", False),
    ("linux", "(<<uint32 0>>,)\n", False), ("linux", "", False),
    ("darwin", "Dark\n", True), ("darwin", "", False)])
def test_the_system_is_asked_whether_it_is_dark(monkeypatch, platform,
                                                printed, dark):
    monkeypatch.setattr(system.sys, "platform", platform)
    monkeypatch.setattr(system, "_output", lambda *command: printed)
    assert system.system_is_dark() is dark


def test_a_system_that_cannot_be_asked_counts_as_light():
    assert system._output("pymappr-no-such-program") == ""


# ------------------------------------------------------------- the colours

def _luminance(color: str) -> float:
    parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = (c / 12.92 if c <= 0.03928
                        else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(one: str, other: str) -> float:
    light, dark = sorted((_luminance(one), _luminance(other)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


@pytest.mark.parametrize("palette", [LIGHT, DARK], ids=["light", "dark"])
def test_text_is_readable_wherever_it_stands(palette):
    # Apple asks for 4.5:1 at the least.
    for role in ("text", "secondary", "error"):
        for ground in ("window", "card"):
            ratio = _contrast(getattr(palette, role),
                              getattr(palette, ground))
            assert ratio >= 4.5, (role, ground, ratio)


def test_macos_colours_stand_in_only_where_they_are_known():
    palette = aqua_palette(DARK, lambda name: name == "systemLabelColor")
    assert palette.text == "systemLabelColor"
    assert palette.window == DARK.window
    # matplotlib draws with this one and knows no system colours.
    assert aqua_palette(DARK, lambda _name: True).mat == DARK.mat


# --------------------------------------------------------------- the theme

def test_switching_the_appearance_restyles_what_is_already_there(tk_root):
    holder = tk.Toplevel(tk_root)
    holder.withdraw()
    text = tk.Text(holder)
    text.pack()
    try:
        assert theme.apply(tk_root, "light") == "light"
        light = str(text.cget("background"))
        assert theme.apply(tk_root, "dark") == "dark"
        assert theme.current_mode() == theme.appearance() == "dark"
        if not theme.is_aqua(tk_root):     # aqua's names change by themselves
            assert light == LIGHT.field
            assert str(text.cget("background")) == DARK.field
            style = ttk.Style(tk_root)
            assert style.lookup("TFrame", "background") == DARK.window
            assert style.lookup("Card.TFrame", "background") == DARK.card
    finally:
        holder.destroy()
        theme.apply(tk_root, "light")


def test_auto_shows_what_the_system_shows(tk_root, monkeypatch):
    for dark, mode in ((True, "dark"), (False, "light")):
        monkeypatch.setattr(core, "system_is_dark", lambda d=dark: d)
        assert theme.apply(tk_root, "auto") == mode
    assert theme.appearance() == "auto"
    theme.apply(tk_root, "light")


def test_widgets_on_a_card_take_the_cards_background(tk_root):
    theme.apply(tk_root, "light")
    frame = ttk.Frame(tk_root)
    try:
        card = group(frame, "Title")
        inside = ttk.Checkbutton(card, text="In")
        inside.pack()
        help_text = note(card, "Help")
        outside = ttk.Checkbutton(frame, text="Out")
        outside.pack()
        theme.dress(frame)
        theme.dress(frame)      # again, as every switch does
        assert str(outside.cget("style")) == ""
        if not theme.is_aqua(tk_root):
            assert str(inside.cget("style")) == "Card.TCheckbutton"
            assert str(help_text.cget("style")) == "Card.Secondary.TLabel"
    finally:
        frame.destroy()


# ------------------------------------------------------------ the controls

def test_the_tab_view_shows_one_page_at_a_time(tk_root):
    tabs = TabView(tk_root)
    try:
        pages = [ttk.Frame(tabs) for _ in range(3)]
        for page, title in zip(pages, ("One", "Two", "Three")):
            tabs.add(page, text=title)
        assert tabs.index("end") == 3
        assert tabs.select() == str(pages[0])
        tabs.select(str(pages[2]))
        assert tabs.select() == str(pages[2])
        assert tabs.tab(2, "text") == "Three"
        assert [bool(page.winfo_manager()) for page in pages] == [
            False, False, True]
        tabs.control._step(1)       # already at the last one
        assert tabs.control.selected == 2
    finally:
        tabs.destroy()


def test_arrow_keys_on_an_empty_tab_view_do_nothing(tk_root):
    view = TabView(tk_root)
    try:
        view.control._step(1)
        view.control._step(-1)
    finally:
        view.destroy()


def test_a_disabled_toolbar_item_does_nothing(tk_root):
    calls = []
    item = ToolItem(tk_root, "back", "Back", lambda: calls.append(1))
    try:
        item.set_enabled(False)
        item.invoke()
        assert calls == []
        item.set_enabled(True)
        item.invoke()
        assert calls == [1]
    finally:
        item.destroy()


@pytest.mark.parametrize("name", sorted(ICONS))
def test_every_icon_draws(tk_root, name):
    item = ToolItem(tk_root, name, name, lambda: None)
    try:
        item.redraw()
        assert item.find_all()
    finally:
        item.destroy()


def test_a_colour_well_reports_only_what_the_user_picks(tk_root,
                                                        monkeypatch):
    picked = []
    well = ColorWell(tk_root, "#112233", picked.append)
    try:
        well.color = "#445566"
        assert picked == [] and well.color == "#445566"
        answers = iter([(None, None), ((1, 2, 3), "#010203")])
        monkeypatch.setattr("pymappr.ui.controls.colorchooser.askcolor",
                            lambda **_options: next(answers))
        well.pick()                 # cancelled
        assert picked == [] and well.color == "#445566"
        well.pick()
        assert picked == ["#010203"] and well.color == "#010203"
    finally:
        well.destroy()


def test_a_wheel_event_gives_a_direction_on_every_platform():
    class Event:
        def __init__(self, num, delta):
            self.num, self.delta = num, delta

    assert wheel_steps(Event(4, 0)) == wheel_steps(Event("??", 120)) == -1
    assert wheel_steps(Event(5, 0)) == wheel_steps(Event("??", -1)) == 1


def test_the_wheel_over_a_full_list_leaves_the_page_alone(tk_root):
    listbox = tk.Listbox(tk_root, height=3)
    try:
        listbox.pack()
        listbox.insert("end", "one")
        listbox.update_idletasks()
        assert not controls._scrolls_itself(listbox)
        listbox.insert("end", *"abcdefghijkl")
        listbox.update_idletasks()
        assert controls._scrolls_itself(listbox)
        # Tk's own combo box list comes as a name, not a widget.
        assert controls._scrolls_itself(".!combobox.popdown.f.l")
    finally:
        listbox.destroy()


def test_a_dialog_puts_its_default_button_last(tk_root):
    done = []
    tk_root.deiconify()         # a dialog shows only over a shown window
    dialog = Dialog(tk_root, "Title")
    try:
        default = dialog.buttons(default=("Go", lambda: done.append("go")),
                                 cancel=("Cancel", dialog.destroy),
                                 others=(("Other", lambda: None),))
        dialog.present()
        dialog.update()
        places = {child.cget("text"): child.winfo_x()
                  for child in default.master.winfo_children()}
        assert places["Other"] < places["Cancel"] < places["Go"]
        default.invoke()
        assert done == ["go"]
    finally:
        dialog.destroy()
        tk_root.withdraw()


@pytest.mark.parametrize("accept, expected", [(True, "New"), (False, None)])
def test_asking_for_a_name(tk_root, accept, expected):
    def answer() -> None:
        dialog = next(w for w in tk_root.winfo_children()
                      if isinstance(w, simpledialog._StringDialog))
        dialog._var.set("New")
        dialog._accept() if accept else dialog.destroy()

    tk_root.deiconify()
    try:
        tk_root.after(300, answer)
        assert simpledialog.askstring("Save", "Name:", parent=tk_root,
                                      initialvalue="Old") == expected
    finally:
        tk_root.withdraw()


def test_the_name_prompt_is_the_one_the_other_tests_stub():
    from pymappr.handlers import presets, project_files
    assert (app_module.simpledialog is presets.simpledialog
            is project_files.simpledialog is simpledialog)


# --------------------------------------------------------- the main window

@pytest.fixture(scope="module")
def window(tk_root, tmp_path_factory):
    """The real app, with its settings kept in a temporary folder."""
    store = LayerStore()
    if store.check_data():
        pytest.skip("map data not downloaded")
    config = tmp_path_factory.mktemp("config")
    patch = pytest.MonkeyPatch()
    patch.setattr(projects, "config_dir", lambda: config)
    patch.setattr(PyMapprApp, "_auto_update_check", lambda self: None)
    theme.apply(tk_root, "light")
    app = PyMapprApp(tk_root, store, restore_session=False)
    tk_root.update_idletasks()
    yield app
    patch.undo()


def test_picking_an_appearance_shows_and_remembers_it(window):
    window._appearance_var.set("dark")
    window._apply_theme()
    assert theme.current_mode() == "dark"
    assert projects.load_settings()["theme"] == "dark"
    assert window.renderer._mat_color == DARK.mat
    window._appearance_var.set("light")
    window._apply_theme()
    assert window.renderer._mat_color == LIGHT.mat


def test_the_inspector_can_be_put_away_and_brought_back(window):
    menu, index = window._menus._view, window._menus._inspector_index
    window.toggle_inspector()
    assert not window.panel.winfo_manager()
    assert menu.entrycget(index, "label") == "Show Inspector"
    window.toggle_inspector()
    assert window.panel.winfo_manager() == "pack"
    assert menu.entrycget(index, "label") == "Hide Inspector"
    # Back between the map and the window's edge, not after the map.
    order = window.root.pack_slaves()
    assert order.index(window.panel) < order.index(window._map_frame)


@pytest.mark.parametrize("stored, side", [
    ({}, "right"), ({"inspector_side": "left"}, "left"),
    ({"inspector_side": "right"}, "right"),
    ({"inspector_side": "bottom"}, "bottom"),
    ({"inspector_side": "top"}, "right"), ({"inspector_side": 3}, "right"),
    ({"inspector_side": ["left"]}, "right")])
def test_the_inspector_is_on_the_right_until_another_side_is_picked(
        monkeypatch, stored, side):
    monkeypatch.setattr(projects, "load_settings", lambda: stored)
    assert projects.inspector_side() == side


def test_the_inspector_moves_to_the_side_picked(window):
    def side():
        # Not where they are on the screen: Windows lays nothing out in a
        # hidden window. The map takes what the two before it leave.
        parts = [window.panel, window._panel_edge, window._map_frame]
        assert [widget for widget in window.root.pack_slaves()
                if widget in parts] == parts
        sides = {part.pack_info()["side"] for part in parts[:2]}
        assert len(sides) == 1
        return sides.pop()

    def pick(side):
        window._inspector_side.set(side)
        window.on_inspector_side()

    assert side() == "right"
    try:
        pick("left")
        assert projects.inspector_side() == "left"
        assert side() == "left"
        assert window.toolbar_row.inspector_item.icon == "inspector-left"
        window.toggle_inspector()
        pick("right")                   # while hidden: stays hidden
        assert not window.panel.winfo_manager()
        window.toggle_inspector()
        assert side() == "right"
        assert window.panel.pack_info()["fill"] == "y"
        pick("bottom")
        assert projects.inspector_side() == "bottom"
        assert side() == "bottom"
        assert window.panel.pack_info()["fill"] == "x"
        assert str(window._panel_edge["orient"]) == "horizontal"
        assert window.toolbar_row.inspector_item.icon == "inspector-bottom"
        window.toggle_inspector()
        window.toggle_inspector()
        assert side() == "bottom"
        pick("left")
        assert window.panel.pack_info()["fill"] == "y"
        assert str(window._panel_edge["orient"]) == "vertical"
    finally:
        pick("right")


def test_a_wide_page_is_set_out_in_columns_and_back(window):
    area = window.root.nametowidget(window.panel.notebook.tabs()[0])
    body = area.body

    def look():
        return [(widget, {**widget.pack_info(), "in": None})
                for widget in body.winfo_children()
                if widget.winfo_manager() == "pack"]

    before, order = look(), body.pack_slaves()
    assert len(order) == 4
    try:
        area._set_columns(3)
        assert not body.pack_slaves()
        columns = area._columns
        assert body.grid_slaves(row=0) == columns[::-1]
        assert all(column.pack_slaves() for column in columns)
        # Read down each column in turn, the order is the old one.
        assert [widget for column in columns
                for widget in column.pack_slaves()] == order
        assert look() == before
        area._set_columns(6)        # more than there are groups
        assert [len(column.pack_slaves()) for column in area._columns] == [
            1, 1, 1, 1, 0, 0]
    finally:
        area._set_columns(1)
    assert body.pack_slaves() == order and look() == before
    assert not area._columns and not body.grid_slaves()


@pytest.mark.parametrize("heights, count, places", [
    ([], 3, []),
    ([5], 3, [0]),
    ([5, 5, 5], 1, [0, 0, 0]),
    ([100, 100, 100, 500], 4, [0, 1, 2, 3]),
    ([500, 100, 100, 100], 2, [0, 1, 1, 1]),
    ([100, 100, 100, 500], 2, [0, 0, 0, 1]),
    ([0, 0, 0], 2, [0, 0, 1])])
def test_columns_keep_the_order_and_come_out_even(heights, count, places):
    assert even_columns(heights, count) == places


def test_no_split_into_columns_is_shorter():
    from itertools import combinations
    from random import Random

    random = Random(4)
    for _ in range(200):
        heights = [random.randint(1, 60) for _ in range(random.randint(1, 8))]
        count = random.randint(1, 4)
        used = min(count, len(heights))

        def tallest(places):
            return max(sum(h for h, p in zip(heights, places) if p == column)
                       for column in range(used))

        places = even_columns(heights, count)
        assert places == sorted(places) and set(places) == set(range(used))
        splits = ([sum(index >= cut for cut in cuts)
                   for index in range(len(heights))]
                  for cuts in combinations(range(1, len(heights)), used - 1))
        assert tallest(places) == min(map(tallest, splits))


def test_the_toolbar_follows_matplotlibs_tools(window):
    bar, navigation = window.toolbar_row, window.toolbar
    navigation.pan()
    assert bar._pan._checked and not bar._zoom._checked
    navigation.zoom()
    assert bar._zoom._checked and not bar._pan._checked
    navigation.zoom()
    assert not bar._zoom._checked


def test_back_and_forward_wait_for_a_view_to_go_to(window):
    bar, navigation = window.toolbar_row, window.toolbar
    navigation.update()
    assert not bar._back._enabled and not bar._forward._enabled
    navigation.push_current()
    window.renderer.ax.set_xlim(0, 50)
    navigation.push_current()
    assert bar._back._enabled and not bar._forward._enabled
    navigation.back()
    assert not bar._back._enabled and bar._forward._enabled


def test_shortcuts_use_the_platforms_modifier(window):
    root = window.root
    if theme.is_aqua(root):
        # The system's own are left alone: minimize and print.
        assert not root.bind("<Command-m>") and not root.bind("<Command-p>")
        keys = ["<Command-n>", "<Command-s>", "<Command-o>", "<Command-e>"]
    else:
        keys = [f"<Control-{key}>" for key in "npsome"]
    assert all(root.bind(key) for key in keys)


# ------------------------------------------------------ keys and the mouse

def _x11(widget) -> bool:
    return widget.tk.call("tk", "windowingsystem") == "x11"


def test_ctrl_w_in_a_text_box_does_not_close_the_dialog(window):
    """On X11 it is Tk's Cut there; closing would lose what was typed."""
    if not _x11(window.root):
        pytest.skip("only X11 has Ctrl+W as Cut")
    closed = []
    dialog = Dialog(window.root, "Points")
    box = tk.Text(dialog.body)
    box.pack()
    dialog.buttons(default=("Add", lambda: None),
                   cancel=("Cancel", lambda: closed.append(1)))
    window.root.deiconify()      # a dialog hides along with its window
    dialog.present()
    dialog.update()
    try:
        box.focus_force()
        dialog.update()
        box.event_generate("<Control-w>")
        assert not closed
        dialog.focus_force()
        dialog.update()
        dialog.event_generate("<Control-w>")
        assert closed
    finally:
        dialog.destroy()
        window.root.withdraw()


def test_a_page_closed_under_the_pointer_lets_go_of_the_wheel(window):
    top = tk.Toplevel(window.root)
    area = ScrollArea(top, width=100, height=50)
    area.pack()
    area.canvas.event_generate("<Enter>")
    assert top.bind_all("<MouseWheel>")
    top.destroy()
    assert not window.root.bind_all("<MouseWheel>")


def test_dragging_off_a_color_well_cancels(window):
    top = tk.Toplevel(window.root)
    well = ColorWell(top, "#ff0000", lambda color: None)
    well.pack()
    top.update()
    opened = []
    well.on_click(lambda: opened.append(1))
    try:
        well.event_generate("<ButtonRelease-1>", x=5, y=5)
        well.event_generate("<ButtonPress-1>", x=5, y=5)
        well.event_generate("<ButtonRelease-1>", x=500, y=500)
        assert not opened
        well.event_generate("<ButtonPress-1>", x=5, y=5)
        well.event_generate("<ButtonRelease-1>", x=5, y=5)
        assert opened == [1]
    finally:
        top.destroy()


def test_the_map_holds_still_as_the_pointer_comes_and_goes(window):
    if not window.store.has_basemap("relief"):
        pytest.skip("raster basemap not downloaded")
    window.renderer.set_basemap("relief")
    try:
        window.canvas.draw()
        bar = window.status.master
        heights = set()
        x, y = window.renderer.ax.bbox.get_points().mean(axis=0)
        for at in ((0, 0), (x, y), (0, 0)):
            MouseEvent("motion_notify_event", window.canvas, *at)._process()
            window.root.update_idletasks()
            heights.add(bar.winfo_reqheight())
            text = window.toolbar.message.get()
            assert bool(text) == (at != (0, 0)) and "\n" not in text
        assert len(heights) == 1
    finally:
        window.renderer.set_basemap("simple")
        window.canvas.draw()


def test_whats_new_opens_one_window(window):
    window.on_whats_new()
    first = window._whats_new
    window.on_whats_new()
    assert not first.winfo_exists() and window._whats_new.winfo_exists()
    window._whats_new.destroy()


def test_the_edit_menu_acts_on_the_focused_box(window):
    root = window.root
    top = tk.Toplevel(root)
    box = ttk.Entry(top)
    box.pack()
    box.insert(0, "Genus")
    released = []
    box.bind("<KeyRelease>", lambda _e: released.append(1))
    try:
        top.update()
        box.focus_force()
        top.update()
        window._menus._send("<<SelectAll>>")
        assert box.selection_present()
        window._menus._send("<<Cut>>")
        assert box.get() == ""
        # What makes the settings' boxes take the change.
        assert released
    finally:
        top.destroy()


def test_ctrl_a_selects_all_on_linux(window):
    if not _x11(window.root):
        pytest.skip("Tk does this itself elsewhere")
    top = tk.Toplevel(window.root)
    box = ttk.Entry(top)
    box.pack()
    box.insert(0, "Genus")
    try:
        top.update()
        box.focus_force()
        top.update()
        box.event_generate("<Control-a>")
        assert box.selection_present()
    finally:
        top.destroy()


# --------------------------------------------------------------- the panel

def test_settings_of_something_switched_off_take_no_room(window):
    panel = window.panel
    panel.notebook.select(2)
    window.root.update_idletasks()

    def shown(widget) -> bool:
        while widget is not panel:
            if not widget.winfo_manager():
                return False
            widget = widget.master
        return True

    spin = panel.scale_fixed_spin
    assert not shown(spin)
    panel.scale_bar_var.set(True)
    assert not shown(spin)
    panel.scale_length_mode_var.set("Fixed")
    assert shown(spin)
    window.root.update_idletasks()
    assert spin.master.master.master.winfo_reqheight() > 10
    panel.scale_bar_var.set(False)
    panel.scale_length_mode_var.set("Automatic")
    assert not shown(spin)
