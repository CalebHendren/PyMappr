"""PyMappr without its window: the maps the app makes, from a script, the
command line (``cli.py``) or an agent (``mcp_server.py``).

Nothing here imports tkinter, so it runs on a machine with no display. The
settings are the ones a project file holds, under the same names, so a map
made here opens in the app and one made in the app is a template here.
"""

from pymappr.headless.document import MapDocument
from pymappr.headless.settings import MapError

__all__ = ["MapDocument", "MapError"]
