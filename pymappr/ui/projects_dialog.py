"""Project manager dialog: open, rename, or delete saved projects.

Lists every project in the projects folder (newest first). Double-click
or the Open button opens one; ``self.open_path`` holds the chosen file
when the dialog closes (None otherwise). ``renamed`` (original path to
final path, chains collapsed) and ``deleted`` record what changed on
disk, so the caller can keep its open project's path in step.
"""

from __future__ import annotations

import time
from pathlib import Path
from tkinter import messagebox, ttk

from pymappr.files import projects
from pymappr.ui import simpledialog, theme
from pymappr.ui.controls import hide_when_idle, note
from pymappr.ui.dialog import Dialog


class ProjectsDialog(Dialog):
    def __init__(self, master):
        super().__init__(master, "Projects", resizable=(True, True))
        self.open_path: Path | None = None
        self.renamed: dict[Path, Path] = {}
        self.deleted: set[Path] = set()
        self._paths: list[Path] = []

        self._folder_label = note(self.body,
                                  pady=(0, theme.px(8)))
        table = ttk.Frame(self.body)
        table.pack(fill="both", expand=True)
        self._tree = ttk.Treeview(table, columns=("name", "saved"),
                                  show="headings", height=10,
                                  selectmode="browse")
        self._tree.heading("name", text="Name", anchor="w")
        self._tree.heading("saved", text="Last Saved", anchor="w")
        self._tree.column("name", width=theme.px(300))
        self._tree.column("saved", width=theme.px(160))
        scroll = ttk.Scrollbar(table, orient="vertical",
                               command=self._tree.yview)
        self._tree.pack(side="left", fill="both", expand=True)
        self._tree.configure(yscrollcommand=hide_when_idle(
            scroll, side="right", fill="y", before=self._tree))
        self._tree.bind("<Double-Button-1>", lambda _e: self._open())

        self.buttons(
            default=("Open", self._open), cancel=("Cancel", self.destroy),
            others=(("Rename\N{HORIZONTAL ELLIPSIS}", self._rename),
                    ("Delete", self._delete)))
        self.bind("<Return>", lambda _e: self._open())

        self._refresh()
        self.present()
        self.hold(self._tree)

    # ------------------------------------------------------------- internal

    # Time O(p log p), space O(p): p projects.
    def _refresh(self) -> None:
        folder = projects.projects_dir()
        self._folder_label.config(text=f"Projects folder: {folder}")
        self._tree.delete(*self._tree.get_children())
        self._paths = projects.list_projects(folder)
        for index, path in enumerate(self._paths):
            saved = time.strftime("%Y-%m-%d %H:%M",
                                  time.localtime(path.stat().st_mtime))
            self._tree.insert("", "end", iid=str(index),
                              values=(path.stem, saved))
        if self._paths:
            self._tree.selection_set("0")

    def _selected(self) -> Path | None:
        selection = self._tree.selection()
        if not selection:
            return None
        return self._paths[int(selection[0])]

    def _open(self) -> None:
        path = self._selected()
        if path is None:
            return
        self.open_path = path
        self.destroy()

    def _rename(self) -> None:
        path = self._selected()
        if path is None:
            return
        new_name = simpledialog.askstring(
            "Rename project", "New project name:",
            initialvalue=path.stem, parent=self)
        if not new_name or new_name.strip() == path.stem:
            return
        try:
            target = projects.rename_project(path, new_name.strip())
        except OSError as exc:
            messagebox.showerror("Rename project", str(exc), parent=self)
        else:
            self._record_rename(path, target)
        self._refresh()

    def _delete(self) -> None:
        path = self._selected()
        if path is None:
            return
        if not messagebox.askyesno(
                "Delete project",
                f"Delete the project “{path.stem}”?\n\n"
                "This cannot be undone.", parent=self):
            return
        try:
            projects.delete_project(path)
        except OSError as exc:
            messagebox.showerror("Delete project", str(exc), parent=self)
        else:
            self._record_delete(path)
        self._refresh()

    # Time O(r), space O(1): r projects renamed so far.
    def _record_rename(self, old: Path, new: Path) -> None:
        # Compare the text: Windows paths compare without case, which
        # would drop a case-only rename ("survey" -> "Survey").
        if str(old) == str(new):
            return
        for origin, current in self.renamed.items():
            if current == old:  # A -> B then B -> C is recorded as A -> C
                self.renamed[origin] = new
                return
        self.renamed[old] = new

    # Time O(r), space O(r): r projects renamed so far.
    def _record_delete(self, path: Path) -> None:
        for origin, current in list(self.renamed.items()):
            if current == path:  # the file came from an earlier rename
                del self.renamed[origin]
                path = origin
                break
        self.deleted.add(path)
