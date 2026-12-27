"""What changed in each version, in plain words, shown once after an update
and from Help > What's New.

Every release adds its notes at the top of ``NOTES``: what someone making a
map will notice, not how it was done.
"""

from __future__ import annotations

from itertools import islice

from pymappr import __version__
from pymappr.files import projects
from pymappr.updates import parse_version

# Version -> what is new in it; newest first.
NOTES: dict[str, tuple[str, ...]] = {
    "2.0.0": (
        "New layer: Marine provinces, on the Layers tab under Biodiversity "
        "& ecoregions. It takes the place of Marine ecoregions, so older "
        "projects open without that layer.",
        "The settings can sit below the map: View > Inspector Side > Bottom.",
        "Click a point on a flat map to see the record it came from.",
        "Maps with many points or groups draw much faster.",
        "The map no longer jumps as the mouse moves on and off it.",
        "If a map layer is missing, PyMappr offers to download it for you "
        "when you tick its box.",
        "This window appears once after each update. Help > What's New "
        "brings it back.",
    ),
    "1.36.0": (
        "A new look, with light and dark modes: View > Appearance.",
        "Saving a map as PDF or SVG now works in the installed app.",
    ),
}

# The versions shown at once, so the window fits a small screen.
_MOST = 3

Notes = list[tuple[str, tuple[str, ...]]]


def latest() -> Notes:
    """The notes of the newest versions."""
    return list(islice(NOTES.items(), _MOST))


def _used_before() -> bool:
    """Whether some version that did not note its number ran here: each
    left its settings, its session or its last check for updates."""
    folder = projects.config_dir()
    return any(path.exists() for path in (
        folder / "settings.json", folder / "update_check.json",
        projects.session_path()))


# Time and space O(1): only the newest _MOST versions are looked at.
def after_update() -> Notes:
    """The notes to show at this start: those of the versions since the one
    that ran here last. Empty on a first start, and when nothing changed.
    Remembers this version, so they are shown once."""
    settings = projects.load_settings()
    last = settings.get("last_version")
    if last == __version__:
        return []
    first_start = last is None and not _used_before()
    settings["last_version"] = __version__
    projects.save_settings(settings)
    if (first_start
            # Not remembered, they would come back at every start.
            or projects.load_settings().get("last_version") != __version__):
        return []
    since = parse_version(str(last)) if last else ()
    return [(version, lines) for version, lines in latest()
            if parse_version(version) > since]
