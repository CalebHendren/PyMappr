"""The ttk theme for Windows and Linux, drawn to macOS's design.

Each control is a small picture that ttk stretches from its middle, so
the corners stay round at any size. Tk shows a picture's see-through
corners over the widget's own background, so a widget on a card needs a
style whose background is the card's: every style here has a ``Card.``
twin, which :func:`pymappr.ui.theme.core.dress` hands out.
"""

from __future__ import annotations

from tkinter import ttk

from pymappr.ui.theme.images import Sketch
from pymappr.ui.theme.palette import Palette

RADIUS = 6
# ttk works these out from the orientation, putting it before the style's
# name, so their card twins need layouts of their own.
_ORIENTED = {"TScrollbar": ("Vertical", "Horizontal"),
             "TScale": ("Horizontal",)}


class ThemeBuilder:
    """Builds one appearance's ttk theme. Keeps the pictures, which Tk
    drops as soon as Python does."""

    def __init__(self, root, name: str, palette: Palette, px):
        self.root = root
        self.name = name
        self.palette = palette
        self.px = px
        self.style = ttk.Style(root)
        self.photos = []

    def build(self) -> None:
        self.style.theme_create(self.name, parent="default")
        active = self.style.theme_use()
        # Elements belong to the theme in use when they are made.
        self.style.theme_use(self.name)
        try:
            self._base()
            self._buttons()
            self._fields()
            self._toggles()
            self._bars()
            self._cards_and_tables()
        finally:
            self.style.theme_use(active)

    # ----------------------------------------------------------- pictures

    def _photo(self, sketch: Sketch):
        photo = sketch.photo(self.root)
        self.photos.append(photo)
        return photo

    def _box(self, fill, border, ring=None, radius=RADIUS):
        """A control's body, with room around it for a focus ring."""
        px = self.px
        size, inset = px(28), px(2)
        sketch = Sketch(size, size)
        if ring:
            sketch.rounded(0, 0, size, size, px(radius) + inset, ring)
        sketch.framed(inset, inset, size - inset, size - inset,
                      px(radius), fill, border, max(px(1), 1))
        return self._photo(sketch)

    def _stretchy(self, name, default, *states, padding=0) -> None:
        self.style.element_create(
            name, "image", default, *states, border=self.px(11),
            padding=padding, sticky="nsew")

    def _pair(self, style: str, **options) -> None:
        """Configure *style* and its card twin."""
        self.style.configure(style, background=self.palette.window, **options)
        self.style.configure(f"Card.{style}", background=self.palette.card,
                             **options)

    # ------------------------------------------------------------- styles

    def _base(self) -> None:
        p = self.palette
        self.style.configure(
            ".", background=p.window, foreground=p.text, font="TkDefaultFont",
            fieldbackground=p.field, insertcolor=p.text,
            selectbackground=p.accent, selectforeground=p.on_accent,
            borderwidth=0, focuscolor=p.accent, troughcolor=p.track)
        self.style.map(".", foreground=[("disabled", p.disabled)])
        self._pair("TFrame")
        self._pair("TLabel")
        for style, options in label_styles(p).items():
            self._pair(style, **options)
        dot = self._photo(Sketch(1, 1).rounded(0, 0, 1, 1, 0, p.separator))
        self.style.element_create("Separator.separator", "image", dot,
                                  sticky="nsew")
        for orient, sticky in (("Horizontal", "ew"), ("Vertical", "ns")):
            self.style.layout(f"{orient}.TSeparator", [
                ("Separator.separator", {"sticky": sticky})])

    def _buttons(self) -> None:
        p, px = self.palette, self.px
        focus = blend(p.accent, p.window, 0.45)
        self._stretchy(
            "Button.border", self._box(p.control, p.control_border),
            ("disabled", self._box(blend(p.control, p.card, 0.5),
                                   p.card_border)),
            ("pressed", self._box(p.control_pressed, p.control_border)),
            ("focus", self._box(p.control, p.control_border, focus)),
            ("active", self._box(p.control_hover, p.control_border)))
        self._stretchy(
            "Accent.Button.border", self._box(p.accent, p.accent),
            ("disabled", self._box(blend(p.control, p.card, 0.5),
                                   p.card_border)),
            ("pressed", self._box(p.accent_pressed, p.accent_pressed)),
            ("focus", self._box(p.accent, p.accent, focus)))
        clear = self._box((0, 0, 0, 0), (0, 0, 0, 0))
        self._stretchy(
            "Toolbutton.border", clear,
            ("selected", self._box(p.accent, p.accent)),
            ("pressed", self._box(p.pressed, p.pressed)),
            ("focus", self._box((0, 0, 0, 0), focus)),
            ("active", self._box(p.pressed, p.pressed)))

        for style, border in (("TButton", "Button.border"),
                              ("Accent.TButton", "Accent.Button.border"),
                              ("Toolbutton", "Toolbutton.border")):
            layout = [(border, {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [
                    ("Button.label", {"sticky": "nsew"})]})]})]
            self.style.layout(style, layout)
        self._pair("TButton", padding=(px(9), px(5)), anchor="center",
                   width=-6)
        self._pair("Accent.TButton", foreground=p.on_accent)
        self._pair("Toolbutton", padding=(px(6), px(4)), anchor="center")
        for style, options in button_styles().items():
            self._pair(style, **options)
        for prefix in ("", "Card."):
            self.style.map(f"{prefix}Accent.TButton", foreground=[
                ("disabled", p.disabled)])
            self.style.map(f"{prefix}Toolbutton", foreground=[
                ("disabled", p.disabled), ("selected", p.on_accent)])

    def _fields(self) -> None:
        p, px = self.palette, self.px
        ring = blend(p.accent, p.window, 0.55)
        plain = self._box(p.field, p.field_border)
        focused = self._box(p.field, p.accent, ring)
        off = self._box(blend(p.field, p.card, 0.5), p.card_border)
        for name in ("Entry.field", "Spinbox.field"):
            self._stretchy(name, plain, ("disabled", off), ("focus", focused))
        # A read-only combo box is macOS's pop-up button.
        self._stretchy(
            "Combobox.field", plain, ("disabled", off),
            ("readonly", "pressed", self._box(p.control_pressed,
                                              p.control_border)),
            ("readonly", "focus", self._box(p.control, p.control_border,
                                            ring)),
            ("readonly", "active", self._box(p.control_hover,
                                             p.control_border)),
            ("readonly", self._box(p.control, p.control_border)),
            ("focus", focused))

        def arrows(up: bool, down: bool, color: str):
            width, height = px(18), px(20)
            sketch = Sketch(width, height)
            middle, wing, rise = width / 2, px(3), px(3)
            for shown, y, way in ((up, height / 2 - px(2), -1),
                                  (down, height / 2 + px(2), 1)):
                if shown:
                    top = y if up and down else height / 2 - way * rise / 2
                    sketch.line([(middle - wing, top),
                                 (middle, top + way * rise),
                                 (middle + wing, top)], color,
                                px(15) / 10)
            return self._photo(sketch)

        self.style.element_create(
            "Combobox.downarrow", "image", arrows(False, True, p.secondary),
            ("disabled", arrows(False, True, p.disabled)),
            ("readonly", arrows(True, True, p.text)), sticky="")
        self.style.layout("TEntry", [
            ("Entry.field", {"sticky": "nsew", "children": [
                ("Entry.padding", {"sticky": "nsew", "children": [
                    ("Entry.textarea", {"sticky": "nsew"})]})]})])
        self.style.layout("TCombobox", [
            ("Combobox.field", {"sticky": "nsew", "children": [
                ("Combobox.downarrow", {"side": "right", "sticky": ""}),
                ("Combobox.padding", {"sticky": "nsew", "children": [
                    ("Combobox.textarea", {"sticky": "nsew"})]})]})])

        # Tk's own file dialog on Linux has these.
        self.style.layout("TMenubutton", [
            ("Button.border", {"sticky": "nsew", "children": [
                ("Combobox.downarrow", {"side": "right", "sticky": ""}),
                ("Menubutton.padding", {"sticky": "nsew", "children": [
                    ("Menubutton.label", {"sticky": "nsew"})]})]})])
        self._pair("TMenubutton", padding=(px(9), px(5)))

        def stepper(up: bool, color: str):
            width, height = px(16), px(9)
            middle, wing, rise = width / 2, px(3), px(3)
            top = height / 2 + (rise / 2 if up else -rise / 2)
            return self._photo(Sketch(width, height).line(
                [(middle - wing, top),
                 (middle, top + (-rise if up else rise)),
                 (middle + wing, top)], color, px(15) / 10))

        for name, up in (("Spinbox.uparrow", True),
                         ("Spinbox.downarrow", False)):
            self.style.element_create(
                name, "image", stepper(up, p.secondary),
                ("disabled", stepper(up, p.disabled)),
                ("pressed", stepper(up, p.accent)),
                ("active", stepper(up, p.text)), sticky="")
        self.style.layout("TSpinbox", [
            ("Spinbox.field", {"sticky": "nsew", "children": [
                ("null", {"side": "right", "sticky": "", "children": [
                    ("Spinbox.uparrow", {"side": "top", "sticky": "e"}),
                    ("Spinbox.downarrow", {"side": "bottom",
                                           "sticky": "e"})]}),
                ("Spinbox.padding", {"sticky": "nsew", "children": [
                    ("Spinbox.textarea", {"sticky": "nsew"})]})]})])

        for style in ("TEntry", "TCombobox", "TSpinbox"):
            self._pair(style, padding=(px(8), px(4), px(4), px(4)))
            for prefix in ("", "Card."):
                name = prefix + style
                self.style.map(name, foreground=[("disabled", p.disabled)])
        # A pop-up button shows its choice, not a text selection.
        for prefix in ("", "Card."):
            self.style.map(
                f"{prefix}TCombobox",
                selectbackground=[("readonly", p.control)],
                selectforeground=[("readonly", p.text)],
                foreground=[("disabled", p.disabled)])

    def _toggles(self) -> None:
        p, px = self.palette, self.px
        size = px(16)
        gap = px(6)     # between the box and its text
        ring = blend(p.accent, p.window, 0.45)

        def check(fill, border, mark=None, focus=False):
            sketch = Sketch(size + gap, size)
            if focus:
                sketch.rounded(0, 0, size, size, px(5), ring)
            sketch.framed(px(1), px(1), size - px(1), size - px(1), px(4),
                          fill, border, max(px(1), 1))
            if mark:
                sketch.line([(size * .29, size * .52), (size * .44, size * .67),
                             (size * .71, size * .34)], mark, size * .11)
            return self._photo(sketch)

        def radio(fill, border, mark=None, focus=False):
            sketch = Sketch(size + gap, size)
            if focus:
                sketch.oval(0, 0, size, size, ring)
            edge = px(1)
            sketch.oval(edge, edge, size - edge, size - edge, border)
            sketch.oval(edge * 2, edge * 2, size - edge * 2, size - edge * 2,
                        fill)
            if mark:
                sketch.oval(size * .34, size * .34, size * .66, size * .66,
                            mark)
            return self._photo(sketch)

        faded = blend(p.control, p.card, 0.5)
        for name, draw in (("Checkbutton", check), ("Radiobutton", radio)):
            self.style.element_create(
                f"{name}.indicator", "image", draw(p.control, p.thumb),
                ("disabled", "selected", draw(faded, p.card_border,
                                              p.disabled)),
                ("disabled", draw(faded, p.card_border)),
                ("selected", "pressed", draw(
                    p.accent_pressed, p.accent_pressed, p.on_accent)),
                ("selected", "focus", draw(p.accent, p.accent, p.on_accent,
                                           True)),
                ("selected", draw(p.accent, p.accent, p.on_accent)),
                ("pressed", draw(p.control_pressed, p.thumb)),
                ("focus", draw(p.control, p.thumb, focus=True)),
                sticky="w", width=size + gap)
            self.style.layout(f"T{name}", [
                (f"{name}.padding", {"sticky": "nsew", "children": [
                    (f"{name}.indicator", {"side": "left", "sticky": ""}),
                    (f"{name}.label", {"side": "left",
                                       "sticky": "nsew"})]})])
            self._pair(f"T{name}", padding=(0, px(3)))

    def _bars(self) -> None:
        p, px = self.palette, self.px
        across = px(12)
        slim, inset = px(6), px(3)

        def thumb(color, vertical):
            long = px(24)
            if vertical:
                return self._photo(Sketch(across, long).rounded(
                    inset, inset, inset + slim, long - inset, slim / 2,
                    color))
            return self._photo(Sketch(long, across).rounded(
                inset, inset, long - inset, inset + slim, slim / 2, color))

        for orient, vertical in (("Vertical", True), ("Horizontal", False)):
            element = f"{orient}.Scrollbar.thumb"
            border = (0, px(8)) if vertical else (px(8), 0)
            self.style.element_create(
                element, "image", thumb(p.thumb, vertical),
                ("disabled", thumb((0, 0, 0, 0), vertical)),
                ("pressed", thumb(p.thumb_hover, vertical)),
                ("active", thumb(p.thumb_hover, vertical)),
                border=border, sticky="nsew")
            # No trough: only the thumb shows, as on macOS.
            children = [(element, {"expand": True, "sticky": "nsew"})]
            for prefix in ("", "Card."):
                self.style.layout(f"{orient}.{prefix}TScrollbar", [
                    ("Scrollbar.padding", {"sticky": "nsew",
                                           "children": children})])
        self._pair("TScrollbar")

        knob_size, rail = px(18), px(4)

        def knob(fill):
            return self._photo(
                Sketch(knob_size, knob_size)
                .oval(0, px(1), knob_size, knob_size, (0, 0, 0, 40))
                .oval(px(1), px(1), knob_size - px(1), knob_size - px(1),
                      p.control_border)
                .oval(px(2), px(2), knob_size - px(2), knob_size - px(2),
                      fill))

        face = "#ffffff" if p.window == "#ffffff" else "#d6d6da"
        self.style.element_create("Horizontal.Scale.slider", "image",
                                  knob(face), ("disabled", knob(p.control)),
                                  sticky="")
        trough = self._photo(Sketch(px(12), knob_size).rounded(
            0, (knob_size - rail) / 2, px(12), (knob_size + rail) / 2,
            rail / 2, blend(p.thumb, p.card, 0.6)))
        self.style.element_create("Horizontal.Scale.trough", "image", trough,
                                  border=(px(4), 0), sticky="ew")
        for prefix in ("", "Card."):
            self.style.layout(f"Horizontal.{prefix}TScale", [
                ("Horizontal.Scale.trough", {"sticky": "ew", "children": [
                    ("Horizontal.Scale.slider", {"side": "left",
                                                 "sticky": ""})]})])
        self._pair("TScale")

    def _cards_and_tables(self) -> None:
        p, px = self.palette, self.px
        side = px(32)
        card = self._photo(Sketch(side, side).framed(
            0, 0, side, side, px(10), p.card, p.card_border, max(px(1), 1)))
        self.style.element_create("Labelframe.border", "image", card,
                                  border=px(12), sticky="nsew")
        self.style.configure("Horizontal.TProgressbar", background=p.accent,
                             troughcolor=p.track, thickness=px(6),
                             borderwidth=0)

        self.style.layout("TLabelframe", [
            ("Labelframe.border", {"sticky": "nsew"})])
        self.style.configure("TLabelframe", background=p.window,
                             labeloutside=True,
                             labelmargins=(px(4), 0, 0, px(4)))
        self.style.configure("TLabelframe.Label", background=p.window,
                             foreground=p.text, font="PyMapprHeadline")

        # A card with no title gives the title no room.
        self.style.configure("Untitled.TLabelframe", labelmargins=0)
        self.style.configure("Untitled.TLabelframe.Label",
                             font="PyMapprNone")

        field = self._photo(Sketch(side, side).framed(
            0, 0, side, side, px(RADIUS), p.field, p.field_border,
            max(px(1), 1)))
        self.style.element_create("Treeview.field", "image", field,
                                  border=px(8), sticky="nsew")
        self.style.layout("Treeview", [
            ("Treeview.field", {"sticky": "nsew", "children": [
                ("Treeview.padding", {"sticky": "nsew", "children": [
                    ("Treeview.treearea", {"sticky": "nsew"})]})]})])
        self._pair("Treeview", padding=px(2), rowheight=px(24))
        for style in ("Treeview", "Card.Treeview"):
            self.style.configure(style, fieldbackground=p.field,
                                 foreground=p.text)
            # The rows are painted over the field in this colour.
            self.style.configure(style, background=p.field)
            self.style.map(style, background=[("selected", p.accent)],
                           foreground=[("selected", p.on_accent)])
            self.style.configure(
                f"{style}.Heading", background=p.field,
                foreground=p.secondary, font="PyMapprSmall",
                padding=(px(6), px(4)), relief="flat")
            self.style.map(f"{style}.Heading",
                           background=[("active", p.field)])


def label_styles(palette: Palette) -> dict[str, dict]:
    """The text styles, on every platform."""
    return {
        "Secondary.TLabel": {"foreground": palette.secondary,
                             "font": "PyMapprSmall"},
        "Headline.TLabel": {"font": "PyMapprHeadline"},
        "Error.TLabel": {"foreground": palette.error,
                         "font": "PyMapprSmall"},
    }


def button_styles() -> dict[str, dict]:
    """The text of the flat buttons, on every platform: a folding
    section's header, and the Bold, Italic and Underline toggles."""
    return {
        "Disclosure.Toolbutton": {"font": "PyMapprHeadline", "anchor": "w"},
        "B.Toolbutton": {"font": "PyMapprBold"},
        "I.Toolbutton": {"font": "PyMapprItalic"},
        "U.Toolbutton": {"font": "PyMapprUnderline"},
    }


def blend(color: str, over: str, amount: float) -> str:
    """*amount* of *color* laid over *over*, both hex."""
    pairs = zip(*((int(c[i:i + 2], 16) for i in (1, 3, 5))
                  for c in (color, over)))
    return "#" + "".join(f"{round(a * amount + b * (1 - amount)):02x}"
                         for a, b in pairs)
