"""The colours, by role. Light and dark follow macOS's own values; on
macOS itself the system's semantic colours stand in for them."""

from __future__ import annotations

from dataclasses import dataclass, fields, replace


@dataclass(frozen=True)
class Palette:
    """One appearance's colours. ``mat`` is always a plain hex colour: it
    goes to matplotlib, which knows nothing of the system's names."""

    window: str         # toolbar, inspector, dialogs, status bar
    card: str           # group boxes
    card_border: str
    text: str
    secondary: str      # help text, captions
    disabled: str
    separator: str
    control: str        # push buttons and pop-up buttons
    control_border: str
    control_hover: str
    control_pressed: str
    field: str          # text boxes, lists, tables
    field_border: str
    accent: str
    accent_pressed: str
    on_accent: str
    hover: str          # behind a toolbar item under the pointer
    pressed: str
    track: str          # behind the tabs; slider and scroll bar troughs
    segment: str        # the selected tab
    thumb: str          # scroll bars
    thumb_hover: str
    error: str
    mat: str


LIGHT = Palette(
    window="#ffffff", card="#f5f5f7", card_border="#e6e6ea",
    text="#1d1d1f", secondary="#6b6b70", disabled="#b4b4b9",
    separator="#e0e0e4",
    control="#ffffff", control_border="#d2d2d7", control_hover="#fafafa",
    control_pressed="#e6e6ea",
    field="#ffffff", field_border="#d2d2d7",
    accent="#0088ff", accent_pressed="#0070d6", on_accent="#ffffff",
    hover="#f0f0f2", pressed="#e2e2e6",
    track="#ebebee", segment="#ffffff",
    thumb="#c4c4c9", thumb_hover="#98989d",
    error="#d70015", mat="#ececec")

DARK = Palette(
    window="#1e1e1e", card="#2a2a2c", card_border="#38383a",
    text="#f0f0f2", secondary="#a4a4a9", disabled="#66666a",
    separator="#3a3a3c",
    control="#48484a", control_border="#545457", control_hover="#505053",
    control_pressed="#636366",
    field="#1a1a1b", field_border="#48484a",
    accent="#0091ff", accent_pressed="#0a74d1", on_accent="#ffffff",
    hover="#2f2f31", pressed="#434346",
    track="#2f2f31", segment="#636366",
    thumb="#5c5c60", thumb_hover="#8a8a8f",
    error="#ff6165", mat="#1e1e1e")

# macOS's names for the same roles. A name this Tk or macOS does not know
# falls back to the fixed colour. They change with the appearance by
# themselves.
AQUA = {
    "window": "systemWindowBackgroundColor",
    # What aqua paints inside a group box.
    "card": "systemWindowBackgroundColor1",
    "text": "systemLabelColor",
    "secondary": "systemSecondaryLabelColor",
    "disabled": "systemDisabledControlTextColor",
    "separator": "systemSeparatorColor",
    "field": "systemTextBackgroundColor",
    "accent": "systemControlAccentColor",
    "hover": "systemWindowBackgroundColor1",
    "pressed": "systemWindowBackgroundColor3",
    "track": "systemWindowBackgroundColor2",
}


def aqua_palette(base: Palette, known) -> Palette:
    """*base* with the system's colours in place of the fixed ones, for
    each name that *known(name)* accepts."""
    roles = {field.name for field in fields(Palette)}
    return replace(base, **{role: name for role, name in AQUA.items()
                            if role in roles and known(name)})
