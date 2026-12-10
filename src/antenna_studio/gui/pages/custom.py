"""Custom: write or open a JSON antenna specification, check it as you type, preview it, and run it.

The check is the same as ``antenna-studio spec check`` (format: docs/custom.md).
"""

from __future__ import annotations

import json
import re
import tempfile
from importlib.resources import files
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from antenna_studio.config.settings import load_settings
from antenna_studio.gui.run_panel import RunPanel
from antenna_studio.gui.widgets import Badge, Card, FitImage, JobBridge, fill, label, page_header, row, table
from antenna_studio.jobs.runner import run_spec


def example_text() -> str:
    return (files("antenna_studio.custom") / "examples" / "inset_patch.json").read_text(encoding="utf-8")


class CustomPage(QWidget):
    def __init__(self, bridge: JobBridge, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("page")
        self.target: Any = run_spec  # the job's function (replaced in tests)
        self.path: Path | None = None
        self.dirty = False
        self.valid = False
        self.preview_dir = Path(tempfile.mkdtemp(prefix="antenna-studio-spec-"))
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(500)
        self._debounce.timeout.connect(self.check)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 24)
        outer.setSpacing(14)
        outer.addWidget(
            page_header(
                "Custom",
                "Describe any antenna as a JSON specification; it is checked as you type (format: docs/custom.md).",
            )
        )
        cols = QHBoxLayout()
        cols.setSpacing(16)
        outer.addLayout(cols, 1)

        edit_card = Card("Specification")
        new = QPushButton("New")
        open_btn = QPushButton("Open")
        self.save_btn = QPushButton("Save")
        save_as = QPushButton("Save as")
        new.clicked.connect(self.new)
        open_btn.clicked.connect(self.open)
        self.save_btn.clicked.connect(lambda: self.save())
        save_as.clicked.connect(lambda: self.save(ask=True))
        edit_card.body.addWidget(row(new, open_btn, self.save_btn, save_as))
        self.file = label("Unsaved", "hint", wrap=False)
        edit_card.body.addWidget(self.file)
        self.editor = QPlainTextEdit()
        self.editor.setObjectName("console")
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono.setPointSize(10)
        self.editor.setFont(QFont(mono))
        self.editor.setTabStopDistance(24)
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)  # JSON reads best unwrapped
        self.editor.textChanged.connect(self._edited)
        edit_card.body.addWidget(self.editor, 1)
        self.state = Badge()
        edit_card.body.addWidget(row(self.state))
        self.problems = label("", "error")
        edit_card.body.addWidget(self.problems)
        self.build_btn = QPushButton("Build")
        self.solve_btn = QPushButton("Solve")
        self.tune_btn = QPushButton("Tune")
        self.tune_btn.setObjectName("primary")
        for b, mode in ((self.build_btn, "build"), (self.solve_btn, "solve"), (self.tune_btn, "tune")):
            b.clicked.connect(lambda _=False, m=mode: self.start(m))
            b.setMinimumWidth(92)
        edit_card.body.addWidget(row(self.build_btn, self.solve_btn, self.tune_btn))
        cols.addWidget(edit_card, 5)

        right = QVBoxLayout()
        right.setSpacing(16)
        cols.addLayout(right, 6)
        preview = Card("Preview")
        self.figure = FitImage()
        preview.body.addWidget(self.figure, 1)
        self.tuned = table(["Tuned variable", "Role", "Range", "Start"], align_right=[3])
        self.tuned.setProperty("fit_rows", True)
        preview.body.addWidget(self.tuned)
        self.notes = label("", "note")
        preview.body.addWidget(self.notes)
        right.addWidget(preview, 3)
        self.run = RunPanel(bridge)
        self.run.busy_changed.connect(lambda _: self._set_buttons())
        right.addWidget(self.run, 2)
        self.new()

    # ------------------------------------------------------------------ the file
    def _set_text(self, text: str) -> None:
        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.blockSignals(False)
        self.check()

    def _edited(self) -> None:
        self.dirty = True
        self._show_file()
        self._debounce.start()

    def _show_file(self) -> None:
        name = str(self.path) if self.path else "Unsaved"
        self.file.setText(name + (" (changed)" if self.dirty and self.path else ""))

    def new(self) -> None:
        self.path = None
        self.dirty = True
        self._set_text(example_text())
        self._show_file()

    def open_text(self, text: str) -> None:
        """Show ``text`` as a new, unsaved specification (from the assistant)."""
        self.path = None
        self._set_text(text)
        self.dirty = True
        self._show_file()

    def open(self, path: Path | None = None) -> None:
        if path is None:
            chosen, _ = QFileDialog.getOpenFileName(self, "Antenna specification", str(self._folder()), "JSON (*.json)")
            if not chosen:
                return
            path = Path(chosen)
        self.path = path
        self._set_text(path.read_text(encoding="utf-8"))
        self.dirty = False
        self._show_file()

    def _folder(self) -> Path:
        return Path(load_settings().projects.dir) / "specs"

    def save(self, ask: bool = False) -> Path | None:
        target = self.path
        if ask or target is None:
            if ask:
                chosen, _ = QFileDialog.getSaveFileName(
                    self, "Save specification", str(self._suggested()), "JSON (*.json)"
                )
                if not chosen:
                    return None
                target = Path(chosen)
            else:
                target = self._suggested()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.editor.toPlainText(), encoding="utf-8")
        self.path, self.dirty = target, False
        self._show_file()
        return target

    def _suggested(self) -> Path:
        try:
            name = str(json.loads(self.editor.toPlainText()).get("name", "design"))
        except (ValueError, AttributeError):
            name = "design"
        stem = re.sub(r"\W+", "_", name).strip("_").lower()[:50] or "design"
        folder = self._folder()
        path, n = folder / f"{stem}.json", 1
        while path.exists() and path != self.path:
            n += 1
            path = folder / f"{stem}_{n}.json"
        return path

    # ------------------------------------------------------------------ check and preview
    def check(self) -> None:
        from antenna_studio.custom.build import SpecError, load
        from antenna_studio.reporting.figures import geometry_figure

        self.valid = False
        text = self.editor.toPlainText()
        try:
            data = json.loads(text)
            design = load(data if isinstance(data, dict) else {})
        except json.JSONDecodeError as e:
            self._problems([f"not valid JSON: {e.msg} (line {e.lineno}, column {e.colno})"])
            return
        except SpecError as e:
            self._problems(e.problems)
            return
        except Exception as e:  # anything else the checker raises is a problem to show, not a crash
            self._problems([str(e)])
            return
        self.valid = True
        self.state.set("Specification OK", "met")
        self.problems.setText("")
        spec = design.spec
        fill(
            self.tuned,
            [
                [k, "frequency" if v.freq_scaling else "shape", f"{v.min:g} – {v.max:g}", f"{v.value:g}"]
                for k, v in spec.variables.items()
                if v.tune
            ],
        )
        self.notes.setText("\n".join(f"Note: {w}" for w in design.warnings))
        try:
            path, _ = geometry_figure(design.model, {}, self.preview_dir / "geometry.png")
            self.figure.set_image(str(path))
        except Exception as e:  # a drawing problem must not block the editor
            self.figure.clear_image(f"No preview: {e}")
        self._set_buttons()

    def _problems(self, problems: list[str]) -> None:
        n = len(problems)
        self.state.set(f"{n} problem{'s' if n != 1 else ''}", "not_met")
        self.problems.setText("\n".join(f"• {p}" for p in problems))
        self._set_buttons()

    # ------------------------------------------------------------------ run
    def _set_buttons(self) -> None:
        for b in (self.build_btn, self.solve_btn, self.tune_btn):
            b.setEnabled(self.valid and not self.run.busy)

    def start(self, mode: str) -> None:
        self._debounce.stop()
        self.check()
        if not self.valid:
            return
        path = self.save() if self.dirty or self.path is None else self.path
        if path is None:
            return
        self.run.start(
            self.target, path, load_settings(), mode, title=f"{mode.capitalize()} running", label=f"{path.stem} {mode}"
        )


__all__ = ["CustomPage", "example_text"]
