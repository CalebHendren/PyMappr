"""The app's look: macOS's design, in light and dark.

On macOS the widgets are the system's own (ttk's aqua theme) and the
colours are the system's semantic ones. Windows and Linux have no such
widgets, so :mod:`styles` draws a ttk theme to the same design there.

``apply(root, wanted)`` sets the look up or switches it, and
``dress(widget)`` puts it on everything ttk styles do not reach: plain tk
widgets, the canvas-drawn controls, and ttk widgets sitting on a card.
"""

from __future__ import annotations

from pymappr.ui.theme.core import (appearance, apply, colors, current_mode,
                                   dress, is_aqua, px)
from pymappr.ui.theme.system import APPEARANCES, system_is_dark

__all__ = ["APPEARANCES", "appearance", "apply", "colors", "current_mode",
           "dress", "is_aqua", "px", "system_is_dark"]
