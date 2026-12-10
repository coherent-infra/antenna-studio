"""The run panel every work page shares: status, progress, the live log, the result, and cancel."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QPlainTextEdit, QProgressBar, QPushButton, QWidget

from antenna_studio.gui.widgets import Badge, Card, JobBridge, label, row
from antenna_studio.jobs import Event, Job, JobState

_SOLVE = re.compile(r"\bsolve (\d+)\b")


class RunPanel(Card):
    """Starts a job through ``bridge`` and follows it. ``busy_changed`` fires when a run starts or ends,
    so the page can enable its own buttons."""

    busy_changed = Signal(bool)

    def __init__(self, bridge: JobBridge, title: str = "Run", parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        self.bridge = bridge
        self.job: Job | None = None
        self.run_dir: Path | None = None
        self.status = Badge("Ready", "neutral")
        self.step = label("", "hint", wrap=False)
        self.body.addWidget(row(self.status, self.step))
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.setRange(0, 1)
        self.body.addWidget(self.progress)
        self.console = QPlainTextEdit()
        self.console.setObjectName("console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(5000)
        self.body.addWidget(self.console, 1)
        self.result = label("", "hint")
        self.body.addWidget(self.result)
        self.open_report = QPushButton("Open report")
        self.open_folder = QPushButton("Open folder")
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("danger")
        for b in (self.open_report, self.open_folder, self.cancel_btn):
            b.setEnabled(False)
        self.open_report.clicked.connect(lambda: self.open("report.html"))
        self.open_folder.clicked.connect(lambda: self.open(""))
        self.cancel_btn.clicked.connect(self.cancel)
        self.body.addWidget(row(self.open_report, self.open_folder, self.cancel_btn))
        bridge.job_event.connect(self._on_event)
        bridge.done.connect(self._on_done)

    @property
    def busy(self) -> bool:
        return self.job is not None and not self.job.state.done

    def start(self, target: Callable[..., Any], *args: Any, title: str, label: str = "") -> Job:
        """Run ``target(*args, stop=...)`` in the background; ``title`` names it in the status badge."""
        self.console.clear()
        self.result.setText("")
        self.run_dir = None
        self.open_report.setEnabled(False)
        self.open_folder.setEnabled(False)
        self.status.set(title, "running")
        self.step.setText("")
        self.progress.setRange(0, 0)
        self.job = self.bridge.submit(target, *args, label=label or title)
        self.cancel_btn.setEnabled(True)
        self.busy_changed.emit(True)
        return self.job

    def cancel(self) -> None:
        if self.busy and self.job is not None:
            self.bridge.cancel(self.job.id)
            self.step.setText("Stopping after the current solve...")

    def open(self, name: str) -> None:
        if self.run_dir is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.run_dir / name if name else self.run_dir)))

    def _on_event(self, ev: Event) -> None:
        if self.job is None or ev.job_id != self.job.id or ev.kind != "log":
            return
        self.console.appendPlainText(ev.message)
        m = _SOLVE.search(ev.message)
        if m:
            self.step.setText(f"Solve {m.group(1)}")

    def _on_done(self, job: Job) -> None:
        if self.job is None or job.id != self.job.id:
            return
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        self.step.setText("")
        self.cancel_btn.setEnabled(False)
        if job.state is JobState.FINISHED:
            s = job.result or {}
            tune = s.get("tuning")
            if tune:
                ok = bool(tune["success"])
                self.status.set("Targets met" if ok else "Targets not met", "met" if ok else "not_met")
            else:
                self.status.set(f"{str(s.get('mode', 'run')).capitalize()} finished", "met")
            self.result.setText(result_text(s))
            if s.get("project"):
                self.run_dir = Path(s["project"]).parent
                self.open_folder.setEnabled(True)
                self.open_report.setEnabled((self.run_dir / "report.html").exists())
        elif job.state is JobState.CANCELLED:
            self.status.set("Cancelled", "neutral")
            self.result.setText(job.error)
        else:
            self.status.set("Failed", "failed")
            self.result.setText(job.error.splitlines()[0] if job.error else "the run failed")
            if job.error and "\n" in job.error.strip():  # a traceback: the full text goes in the log
                self.console.appendPlainText(job.error)
        self.busy_changed.emit(False)


def result_text(s: dict[str, Any]) -> str:
    parts = []
    r = s.get("result") or {}
    if r:
        parts.append(f"S11 minimum {r['s11_min_db']:.2f} dB at {r['f_res_ghz']:.4f} GHz".replace("-", "−"))
        band = r.get("band_10db_ghz")
        if band:
            parts.append(f"−10 dB band {band[0]:.4f}–{band[1]:.4f} GHz")
    t = s.get("tuning")
    if t:
        parts.append(f"{t['solves']} solve{'s' if t['solves'] != 1 else ''}")
    if s.get("project"):
        parts.append(f"run folder {Path(s['project']).parent.name}")
    return " · ".join(parts)


__all__ = ["RunPanel", "result_text"]
