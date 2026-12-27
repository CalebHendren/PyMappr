"""What the operating system says: whether it is set to dark."""

from __future__ import annotations

import os
import subprocess
import sys

# The stored setting: follow the system, or always one of the two.
APPEARANCES = ("auto", "light", "dark")

_TIMEOUT_S = 1.0


def _output(*command: str) -> str:
    """What *command* prints, or "" when it cannot run."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        # PyInstaller points the loader at the bundled libraries, which a
        # system program must not pick up.
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if original:
            env["LD_LIBRARY_PATH"] = original
    try:
        return subprocess.run(
            command, capture_output=True, text=True, timeout=_TIMEOUT_S,
            env=env, stdin=subprocess.DEVNULL, check=False).stdout
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return ""


def _windows_is_dark() -> bool:
    import winreg

    try:
        with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes"
                r"\Personalize") as key:
            value, _kind = winreg.QueryValueEx(key, "AppsUseLightTheme")
    except OSError:
        return False
    return value == 0


def _linux_is_dark() -> bool:
    """The desktop portal's colour scheme: 1 is "prefer dark"."""
    answer = _output(
        "gdbus", "call", "--session", "--timeout", "1",
        "--dest", "org.freedesktop.portal.Desktop",
        "--object-path", "/org/freedesktop/portal/desktop",
        "--method", "org.freedesktop.portal.Settings.Read",
        "org.freedesktop.appearance", "color-scheme")
    return "uint32 1>" in answer


def system_is_dark() -> bool:
    """Whether the system is set to dark; False when it does not say."""
    if sys.platform == "win32":
        return _windows_is_dark()
    if sys.platform == "darwin":
        return _output("defaults", "read", "-g",
                       "AppleInterfaceStyle").strip() == "Dark"
    return _linux_is_dark()
