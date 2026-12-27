"""Tests for the control panel's legend settings.

These build a real Tk widget tree, so they skip wherever Tk cannot open a
display (a headless Linux runner, typically).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest

from pymappr.styling.legend import LegendOptions, row_key
from pymappr.styling.styles import (POINT_EDGE_COLOR, POINT_EDGE_WIDTH,
                                    PointStyle)
from pymappr.ui.control_panel import ControlPanel
from pymappr.ui.legend_editor import LegendEditorDialog


class _FakeApp:
    """Swallows every handler the panel wires its widgets to."""

    def __getattr__(self, _name):
        return lambda *args, **kwargs: None


@pytest.fixture(scope="module")
def tk_root():
    """One Tk root for the whole module.

    Creating and destroying a root per test makes Tcl fall over part way
    through the run ("Can't find a usable init.tcl"), which showed up as
    tests quietly skipping rather than failing.
    """
    try:
        root = tk.Tk()
    except tk.TclError as exc:                      # pragma: no cover
        pytest.skip(f"no Tk display: {exc}")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def panel(tk_root):
    widget = ControlPanel(tk_root, _FakeApp())
    widget.pack()
    tk_root.update_idletasks()
    yield widget
    widget.destroy()


def test_legend_gets_its_own_tab(panel):
    titles = [panel.notebook.tab(i, "text")
              for i in range(panel.notebook.index("end"))]
    assert titles == ["Data", "Legend", "Map", "Layers", "Labels"]


def test_panel_defaults_match_the_dataclass_defaults(panel):
    # A widget seeded with the wrong default would silently change every
    # legend the first time the panel is read.
    assert panel.legend_options() == LegendOptions()


def test_every_option_round_trips_through_the_widgets(panel):
    custom = LegendOptions(
        show=False, title="Key", location="lower left", hierarchy="never",
        order="count_desc", counts=True, count_format="%",
        blank_label="(none)", section_titles=False, title_separator=" > ",
        dataset_prefix=False, empty_groups=True, indent=1, bold_groups=False,
        group_spacer=False, group_swatch="child",
        symbol_swatch_color="#112233", columns=3, label_spacing=1.2,
        column_spacing=3.0, handle_text_pad=1.1, handle_length=4.0,
        border_pad=0.9, marker_scale=2.0, frame=False, frame_color="#010203",
        frame_alpha=0.4, frame_edge_color="#040506", frame_width=2.0,
        rounded=False, shadow=True, fontsize=14.0, title_fontsize=18.0,
        font_family="serif", label_color="#070809", title_color="#0a0b0c",
        label_bold=True, label_italic=True, label_underline=True,
        title_bold=False, title_italic=True, title_underline=True,
        title_align="left")
    panel.set_legend_options(custom)
    assert panel.legend_options() == custom


def test_a_blank_swatch_gap_means_automatic(panel):
    panel.legend_vars["handle_text_pad"].set("")
    assert panel.legend_options().handle_text_pad is None
    panel.legend_vars["handle_text_pad"].set("1.5")
    assert panel.legend_options().handle_text_pad == pytest.approx(1.5)


def test_half_typed_numbers_fall_back_instead_of_raising(panel):
    # Spinboxes report on every keystroke, so "" and "-" are ordinary
    # states the panel has to survive rather than error on.
    for partial in ("", "-", ".", "abc"):
        panel.legend_vars["fontsize"].set(partial)
        panel.legend_vars["columns"].set(partial)
        options = panel.legend_options()
        assert options.fontsize == LegendOptions().fontsize
        assert options.columns == LegendOptions().columns


def test_numbers_are_clamped_to_their_range(panel):
    panel.legend_vars["fontsize"].set("999")
    assert panel.legend_options().fontsize == 32.0
    panel.legend_vars["columns"].set("0")
    assert panel.legend_options().columns == 1


def test_colour_swatches_repaint_when_options_are_restored(panel):
    panel.set_legend_options(LegendOptions(frame_color="#abcdef"))
    well = panel._color_buttons[str(panel.legend_vars["frame_color"])]
    assert well.color == "#abcdef"


def test_point_outline_defaults_to_the_old_white_edge(panel):
    assert panel.point_edge() == (POINT_EDGE_COLOR, POINT_EDGE_WIDTH)


def test_point_outline_round_trips_and_repaints_its_swatch(panel):
    panel.set_point_edge("#000000", 0.6)
    assert panel.point_edge() == ("#000000", pytest.approx(0.6))
    well = panel._color_buttons[str(panel.point_edge_color_var)]
    assert well.color == "#000000"
    panel.point_edge_width_var.set("99")
    assert panel.point_edge()[1] == 3.0


def test_typing_redraws_once_the_typing_pauses(panel, tk_root):
    calls = []
    on_key = panel._after_typing(lambda: calls.append(1), delay_ms=20)
    for _key in range(5):
        on_key()
    assert calls == []
    tk_root.after(80, tk_root.quit)
    tk_root.mainloop()
    assert calls == [1]


# ----------------------------------------------------- legend row editor


def _rows():
    return [(row_key("color", "Eleusis"), "Eleusis",
             PointStyle(color="#d62728", marker="Circle"), 0),
            (row_key("pair", "Eleusis", "andina"), "andina",
             PointStyle(color="#d62728", marker="Triangle"), 1),
            (row_key("pair", "Eleusis", "chapadensis"), "chapadensis",
             PointStyle(color="#d62728", marker="Square"), 1),
            (row_key("color", "Xanthopygus"), "Xanthopygus",
             PointStyle(color="#1f77b4", marker="Circle"), 0)]


@pytest.fixture
def editor(tk_root):
    overrides: dict = {}
    changes: list = []
    dialog = LegendEditorDialog(tk_root, _rows(), overrides,
                                lambda: changes.append("change"))
    tk_root.update_idletasks()
    yield dialog, overrides, changes
    if dialog.winfo_exists():
        dialog.destroy()


def test_editor_opens_for_attribute_mode_rows(editor):
    # It used to refuse outright whenever Symbol by was set, which left
    # nested and crossed rows uncustomizable in any way.
    dialog, _overrides, _changes = editor
    assert len(dialog.rows) == 4


def test_setting_a_field_records_only_that_field(editor):
    dialog, overrides, changes = editor
    key = row_key("pair", "Eleusis", "andina")
    dialog._set(key, "label", "A. andina")
    assert overrides[key] == {"label": "A. andina"}
    assert changes  # the map is told to redraw


def test_clearing_a_field_drops_the_override_entirely(editor):
    # A row back at its defaults should leave nothing behind in the project.
    dialog, overrides, _changes = editor
    key = row_key("color", "Eleusis")
    dialog._set(key, "label", "Genus E")
    assert key in overrides
    dialog._set(key, "label", "")
    assert key not in overrides


def test_hiding_and_unhiding_a_row(editor):
    dialog, overrides, _changes = editor
    key = row_key("color", "Eleusis")
    dialog._set(key, "hidden", True)
    assert overrides[key]["hidden"] is True
    dialog._set(key, "hidden", False)
    assert key not in overrides


def test_a_half_typed_size_is_ignored(editor):
    dialog, overrides, _changes = editor
    key = row_key("color", "Eleusis")
    var = tk.StringVar(value="")
    dialog._set_size(key, var)
    assert key not in overrides
    var.set("55")
    dialog._set_size(key, var)
    assert overrides[key]["size"] == 55.0


def test_moving_a_row_writes_a_position_for_every_row(tk_root):
    # A partial ordering would let untouched rows fall to the end, which is
    # not what moving one row up should do.
    overrides: dict = {}
    dialog = LegendEditorDialog(tk_root, _rows(), overrides, lambda: None)
    dialog._move(2, -1)          # chapadensis above andina
    tk_root.update_idletasks()
    assert len(overrides) == 4
    order = {key: value["order"] for key, value in overrides.items()}
    assert order[row_key("pair", "Eleusis", "chapadensis")] < \
        order[row_key("pair", "Eleusis", "andina")]


def test_a_child_cannot_be_moved_out_of_its_parents_block(tk_root):
    # Swapping across the depth boundary would file a species under the
    # wrong genus.
    overrides: dict = {}
    dialog = LegendEditorDialog(tk_root, _rows(), overrides, lambda: None)
    dialog._move(1, -1)          # andina is the first child; up is its genus
    tk_root.update_idletasks()
    assert overrides == {}


def test_a_heading_moves_with_the_rows_under_it(tk_root):
    # Swapping only the two headings left the first one's species under the
    # second.
    overrides: dict = {}
    dialog = LegendEditorDialog(tk_root, _rows(), overrides, lambda: None)
    dialog._move(3, -1)          # Xanthopygus above Eleusis
    tk_root.update_idletasks()
    order = sorted(overrides, key=lambda key: overrides[key]["order"])
    assert order == [row_key("color", "Xanthopygus"),
                     row_key("color", "Eleusis"),
                     row_key("pair", "Eleusis", "andina"),
                     row_key("pair", "Eleusis", "chapadensis")]


def test_a_heading_can_move_down_past_its_own_rows(tk_root):
    overrides: dict = {}
    dialog = LegendEditorDialog(tk_root, _rows(), overrides, lambda: None)
    dialog._move(0, 1)
    tk_root.update_idletasks()
    order = sorted(overrides, key=lambda key: overrides[key]["order"])
    assert order[0] == row_key("color", "Xanthopygus")


def test_a_headings_color_stays_on_its_rows_after_a_move(tk_root,
                                                         monkeypatch):
    built: list = []
    build = LegendEditorDialog._build_row

    def record(dialog, parent, index, key, *rest):
        build(dialog, parent, index, key, *rest)
        built.append((key, dialog._widgets[key]["color"].color))

    monkeypatch.setattr(LegendEditorDialog, "_build_row", record)
    dialog = LegendEditorDialog(tk_root, _rows(), {}, lambda: None)
    dialog._set_color(row_key("color", "Eleusis"), "#123456")
    built.clear()
    dialog._move(2, -1)
    tk_root.update_idletasks()
    assert dict(built) == {
        row_key("color", "Eleusis"): "#123456",
        row_key("pair", "Eleusis", "andina"): "#123456",
        row_key("pair", "Eleusis", "chapadensis"): "#123456",
        row_key("color", "Xanthopygus"): "#1f77b4"}


def test_reset_clears_every_override(tk_root):
    overrides = {row_key("color", "Eleusis"): {"label": "x"}}
    dialog = LegendEditorDialog(tk_root, _rows(), overrides, lambda: None)
    dialog._reset_all()
    tk_root.update_idletasks()
    assert overrides == {}


def test_origin_spinboxes_are_clamped_and_written_back(panel):
    panel.projection_var.set("Globe (Orthographic)")
    panel.proj_lon0_var.set("400")
    panel.proj_lat0_var.set("95")
    assert panel.projection_origin() == (40, 90)
    assert panel.proj_lon0_var.get() == "40"
    assert panel.proj_lat0_var.get() == "90"

    panel.proj_lon0_var.set("-190")
    panel.proj_lat0_var.set("-100")
    assert panel.projection_origin() == (170, -90)
    assert (panel.proj_lon0_var.get(), panel.proj_lat0_var.get()) == (
        "170", "-90")

    panel.proj_lon0_var.set("180")
    panel.proj_lat0_var.set("-90")
    assert panel.projection_origin() == (180, -90)
    assert panel.proj_lon0_var.get() == "180"


@pytest.mark.parametrize("text", ["nan", "inf", "-inf"])
def test_origin_ignores_non_finite_input(panel, text):
    panel.projection_var.set("Globe (Orthographic)")
    panel.proj_lon0_var.set(text)
    panel.proj_lat0_var.set(text)
    assert panel.projection_origin() == (None, None)
    assert panel.proj_lon0_var.get() == text


def test_a_wrapped_origin_is_used_exactly_as_shown(panel):
    panel.projection_var.set("Globe (Orthographic)")
    panel.proj_lon0_var.set("190.1234567")
    panel.proj_lat0_var.set("10")
    lon0, _lat0 = panel.projection_origin()
    assert float(panel.proj_lon0_var.get()) == lon0
    assert lon0 == pytest.approx(-169.8765433)
    # Reading the field again builds the same centre.
    assert panel.projection_origin()[0] == lon0


@pytest.mark.parametrize("text, expected", [
    ("As on screen", None), ("", None),
    ("17 cm (Zootaxa / Phytotaxa page)", 17.0), ("8 cm (one column)", 8.0),
    ("12", 12.0), ("12.5 cm", 12.5), ("12,5", 12.5), ("8CM", 8.0),
])
def test_print_widths_parse(text, expected):
    from pymappr.ui.save_image import parse_print_width
    assert parse_print_width(text) == expected


@pytest.mark.parametrize("text", ["wide", "0.5", "250 cm", "12 in"])
def test_bad_print_widths_are_rejected(text):
    from pymappr.ui.save_image import parse_print_width
    with pytest.raises(ValueError):
        parse_print_width(text)


# ------------------------------------------------------- Ko-fi footer button

class _KofiApp(_FakeApp):
    def __init__(self, dismissed=False):
        self.dismissed = dismissed
        self.persisted = 0

    def kofi_dismissed(self):
        return self.dismissed

    def on_dismiss_kofi(self):
        self.persisted += 1
        self.dismissed = True


def _footer_buttons(widget):
    found, pending = [], [widget]
    while pending:
        w = pending.pop()
        pending.extend(w.winfo_children())
        if isinstance(w, ttk.Button):
            found.append(w.cget("text"))
    return found


def test_kofi_button_has_a_dismiss_control(tk_root):
    app = _KofiApp()
    widget = ControlPanel(tk_root, app)
    widget.pack()
    try:
        assert any("Support on Ko-fi" in t for t in _footer_buttons(widget))
        widget._kofi_dismiss.invoke()
        tk_root.update_idletasks()
        assert app.persisted == 1
        texts = _footer_buttons(widget)
        assert not any("Support on Ko-fi" in t for t in texts)
    finally:
        widget.destroy()


def test_dismissed_kofi_button_stays_hidden_on_the_next_launch(tk_root):
    widget = ControlPanel(tk_root, _KofiApp(dismissed=True))
    widget.pack()
    try:
        texts = _footer_buttons(widget)
        assert not any("Support on Ko-fi" in t for t in texts)
        assert not hasattr(widget, "_kofi_row")
    finally:
        widget.destroy()


def test_a_headings_colour_shows_on_the_rows_that_take_it(editor):
    dialog, overrides, _changes = editor
    heading, own, taken, other = [row[0] for row in dialog.rows]
    dialog._set(own, "color", "#123456")
    before = {key: dialog._widgets[key]["color"].color for key in (own, other)}
    dialog._widgets[heading]["color"]._command("#00ff00")
    assert overrides[heading]["color"] == "#00ff00"
    assert dialog._widgets[taken]["color"].color == "#00ff00"
    assert before == {key: dialog._widgets[key]["color"].color
                      for key in (own, other)}
