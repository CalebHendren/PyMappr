"""``python -m pymappr``: the window, or with a command a map without one."""

import sys

# What pymappr.headless.cli does.
COMMANDS = ("render", "batch", "inspect", "options", "presets", "mcp")


def main() -> int:
    first = sys.argv[1] if len(sys.argv) > 1 else ""
    if first in COMMANDS or first in ("-h", "--help", "--version"):
        from pymappr.headless.cli import main as run
    else:
        from pymappr.app import main as run
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
