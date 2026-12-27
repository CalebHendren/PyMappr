"""Downloads an optional map layer, with a progress bar and a way out."""

from __future__ import annotations

import threading
from tkinter import messagebox, ttk

from pymappr.geo.downloads import NETWORK_ERRORS, ExtraLayer, download_layer
from pymappr.ui import theme
from pymappr.ui.controls import note
from pymappr.ui.dialog import Dialog


class DownloadDialog(Dialog):
    """Downloads *layer* into *folder* while the app waits. ``done`` is True
    once it is there; ``error`` holds what went wrong, if anything did."""

    def __init__(self, master, layer: ExtraLayer, folder, label: str):
        super().__init__(master, "Downloading Layer")
        self.done = False
        self.error: Exception | None = None
        # The worker only writes these; Tk is left to its own thread.
        self._bytes = (0, 0)
        self._expected = layer.megabytes * 1e6
        self._finished = False
        self._stop = threading.Event()

        ttk.Label(self.body, text=f"Downloading the {label} layer"
                  "\N{HORIZONTAL ELLIPSIS}").pack(anchor="w")
        self._bar = ttk.Progressbar(self.body, length=theme.px(320),
                                    maximum=1.0)
        self._bar.pack(fill="x", pady=(theme.px(10), theme.px(6)))
        self._text = note(self.body, "Connecting\N{HORIZONTAL ELLIPSIS}")
        self.buttons(cancel=("Cancel", self._cancel))
        self.protocol("WM_DELETE_WINDOW", self._cancel)

        def work() -> None:
            try:
                download_layer(layer, folder, self._progress,
                               self._stop.is_set)
            except Exception as exc:  # noqa: BLE001 - shown to the user
                self.error = exc
            self._finished = True

        threading.Thread(target=work, daemon=True).start()
        self.present()
        self.hold()
        # Not at once: the caller has yet to wait for this window, and a
        # quick download could have closed it by then.
        self.after(100, self._poll)

    def _progress(self, done: int, total: int) -> None:
        self._bytes = (done, total)

    def _cancel(self) -> None:
        self.destroy()

    def destroy(self) -> None:
        # The worker sees this at its next block and tidies up by itself,
        # also when the whole app is closed.
        self._stop.set()
        super().destroy()

    def _poll(self) -> None:
        if self._finished:
            self.done = self.error is None
            self.destroy()
            return
        done, total = self._bytes
        if total and done >= total:
            self._bar.configure(value=1.0)
            self._text.configure(text="Unpacking\N{HORIZONTAL ELLIPSIS}")
        elif done:
            # Zenodo does not say how much is coming.
            whole = total or self._expected
            self._bar.configure(value=min(done / whole, 1.0))
            self._text.configure(
                text=f"{done / 1e6:.1f} of about {whole / 1e6:.0f} MB")
        self.after(100, self._poll)


def download_with_progress(master, store, layer: ExtraLayer,
                           label: str) -> bool:
    """Download *layer* for *store*, and say so if it fails. True once the
    layer is there; False when it failed or was cancelled."""
    folder = store.downloads_dir()
    if folder is None:
        messagebox.showwarning(
            "Could not download the layer",
            "PyMappr found no folder on this computer where it may save the "
            "layer.", parent=master)
        return False
    dialog = DownloadDialog(master, layer, folder, label)
    master.wait_window(dialog)
    if dialog.error is not None:
        advice = ("Check your internet connection"
                  if isinstance(dialog.error, NETWORK_ERRORS) else
                  "Check that the disk is not full")
        messagebox.showwarning(
            "Could not download the layer",
            f"The {label} layer could not be downloaded. {advice}, then tick "
            "the box again.\n\n"
            f"Details: {dialog.error}", parent=master)
    return dialog.done
