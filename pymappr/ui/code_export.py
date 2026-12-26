"""Export-as-code dialog: show and save the Python/R map script.

Selecting a language box pastes the pre-made functions from
``pymappr/export/templates/`` (filled in with the current map settings) into
the preview.

Two ways to take it away:

* **Save code as** writes a single, self-contained ``.py``/``.R`` file with
  the point data embedded, so you can paste it into an IDE and click Run.
* **Save as working directory** writes a whole runnable project folder
  (the script, the point data as CSV, a dependency manifest, a README,
  and a ``.gitignore``) to point an IDE at.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from pymappr.export import codegen
from pymappr.files import projects
from pymappr.ui import theme
from pymappr.ui.controls import hide_when_idle, note
from pymappr.ui.dialog import Dialog
from pymappr.ui.save_image import parse_print_width

NOTE = ("The script downloads its base layers from Natural Earth, so you "
        "can open it in an IDE and click Run. If a package it needs is "
        "missing, it prints the command to install it (or run it with "
        "--install-deps to install them for you). Save a single "
        "self-contained file, or a whole runnable project folder.")

# The R export reuses the Python code paths where it can, but some styling
# details do not map one-to-one; flag it as best effort in the picker.
LANGUAGE_LABELS = {"R": "R (best effort)"}


class CodeExportDialog(Dialog):
    """Show pre-made Python/R code that recreates the current map."""

    def __init__(self, master, app):
        super().__init__(master, "Export Map as Code",
                         resizable=(True, True))
        self.app = app
        self.minsize(theme.px(700), theme.px(520))

        body = self.body
        note(body, NOTE)

        row = ttk.Frame(body)
        row.pack(fill="x", pady=(theme.px(10), theme.px(8)))
        ttk.Label(row, text="Language:").pack(side="left")
        stored = str(projects.load_settings().get("code_export_language",
                                                  ""))
        self._language_var = tk.StringVar(
            value=stored if stored in codegen.LANGUAGES else "Python")
        for language in codegen.LANGUAGES:
            ttk.Radiobutton(row, text=LANGUAGE_LABELS.get(language, language),
                            value=language,
                            variable=self._language_var,
                            command=self._refresh).pack(side="left",
                                                        padx=(theme.px(10), 0))
        self._status = ttk.Label(row, text="", style="Secondary.TLabel")
        self._status.pack(side="right")

        out_frame = ttk.Frame(body)
        out_frame.pack(fill="both", expand=True)
        self._output = tk.Text(out_frame, height=22, width=80,
                               state="disabled", wrap="none",
                               font="TkFixedFont")
        yscroll = ttk.Scrollbar(out_frame, orient="vertical",
                                command=self._output.yview)
        xscroll = ttk.Scrollbar(out_frame, orient="horizontal",
                                command=self._output.xview)
        yscroll.pack(side="right", fill="y")
        self._output.pack(side="left", fill="both", expand=True)
        self._output.configure(
            yscrollcommand=yscroll.set, xscrollcommand=hide_when_idle(
                xscroll, side="bottom", fill="x", before=self._output))

        self.buttons(
            default=("Save Code As\N{HORIZONTAL ELLIPSIS}", self._save),
            cancel=("Close", self.destroy),
            others=(("Copy Code", self._copy),
                    ("Save as Working Directory\N{HORIZONTAL ELLIPSIS}",
                     self._save_directory)))
        self._refresh()
        self.present()

    # ------------------------------------------------------------- code

    def _figure_size(self) -> tuple[float, float] | None:
        """The exported map size in inches, so the generated code keeps the
        same geometry (fonts and markers at the same relative scale). For a
        portrait map this is the cropped map, not the letterboxed canvas,
        at the print width chosen for saving the map."""
        try:
            try:
                width_cm = parse_print_width(
                    self.app.panel.export_width_var.get())
            except ValueError:
                width_cm = None
            width, height = self.app.renderer.export_size_inches(width_cm)
            return float(width), float(height)
        except Exception:  # noqa: BLE001 - fall back to the default size
            return None

    def _state(self) -> dict:
        """The project state, plus the inset map as the renderer drew it:
        the script redraws the inset's resolved region and projection,
        which the stored options alone do not pin down."""
        state = dict(self.app._collect_state())
        inset_export = getattr(self.app.renderer, "inset_export", None)
        if inset_export is not None:
            state["inset_export"] = inset_export()
        return state

    def _generate(self) -> str:
        return codegen.generate_code(self._state(),
                                     self.app.entries,
                                     self._language_var.get(),
                                     self.app.project_name,
                                     figure_size=self._figure_size())

    def _refresh(self) -> None:
        """Selecting a language box pastes that language's pre-made
        functions (with the current settings) into the preview."""
        language = self._language_var.get()
        settings = projects.load_settings()
        settings["code_export_language"] = language
        projects.save_settings(settings)
        try:
            code = self._generate()
        except Exception as exc:  # noqa: BLE001 - show any build error
            self._status.config(text=f"Could not generate code: {exc}")
            return
        self._output.configure(state="normal")
        self._output.delete("1.0", "end")
        self._output.insert("1.0", code)
        self._output.configure(state="disabled")
        self._status.config(
            text=f"{language} \N{MIDDLE DOT} "
                 f"{len(code.splitlines())} lines")

    def _code_text(self) -> str:
        return self._output.get("1.0", "end").strip()

    def _copy(self) -> None:
        code = self._code_text()
        if not code:
            return
        self.clipboard_clear()
        self.clipboard_append(code)
        self._status.config(text="Code copied to the clipboard.")

    def _save(self) -> None:
        code = self._code_text()
        if not code:
            return
        language = self._language_var.get()
        extension = codegen.CODE_EXTENSIONS[language]
        path = filedialog.asksaveasfilename(
            parent=self, title="Save map code",
            defaultextension=extension,
            initialfile="recreate_map" + extension,
            filetypes=[(f"{language} script", "*" + extension),
                       ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(code + "\n")
        except OSError as exc:
            self._status.config(text=f"Could not save: {exc}")
            return
        self._status.config(text=f"Saved to {path}")

    def _save_directory(self) -> None:
        """Write a whole runnable project folder (script + data + README +
        dependency manifest) that an IDE can be pointed at directly."""
        language = self._language_var.get()
        try:
            files = codegen.generate_working_directory(
                self._state(), self.app.entries, language,
                self.app.project_name, figure_size=self._figure_size())
        except Exception as exc:  # noqa: BLE001 - show any build error
            self._status.config(text=f"Could not build the project: {exc}")
            return
        target = filedialog.askdirectory(
            parent=self, mustexist=True,
            title="Choose a folder for the runnable project")
        if not target:
            return
        folder = Path(target)
        clashes = [rel for rel in files if (folder / rel).exists()]
        if clashes and not messagebox.askyesno(
                "Overwrite files?",
                f"{len(clashes)} file(s) already exist in\n{folder}\n"
                f"(e.g. {clashes[0]}).\n\nOverwrite them?", parent=self):
            return
        try:
            for rel, content in files.items():
                dest = folder / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8")
        except OSError as exc:
            self._status.config(text=f"Could not save the project: {exc}")
            return
        self._status.config(
            text=f"Saved a runnable {language} project to {folder}")
