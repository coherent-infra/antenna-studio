"""Runs: every run folder in the projects folder, newest first, with its result and report."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

from antenna_studio.config.settings import load_settings
from antenna_studio.gui.run_panel import open_in_hfss
from antenna_studio.gui.widgets import Card, fill, label, page_header, row, table


@dataclass(frozen=True)
class RunInfo:
    folder: Path
    started: str
    design: str
    f0: str
    mode: str
    result: str
    s11_f0: str


def read_runs(projects: Path) -> list[RunInfo]:
    out = []
    files = sorted(projects.glob("*/result.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for f in files:
        try:
            d: dict[str, Any] = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        tune = d.get("tuning")
        if tune:
            result = "Targets met" if tune.get("success") else "Targets not met"
        else:
            result = "Not tuned" if d.get("result") else "Built"
        r = d.get("result") or {}
        s11 = f"{r['s11_at_f0_db']:.2f} dB".replace("-", "−") if r.get("s11_at_f0_db") is not None else "—"
        out.append(
            RunInfo(
                folder=f.parent,
                started=d.get("started") or "—",
                design=d.get("label") or d.get("antenna") or f.parent.name,
                f0=f"{d['f0_ghz']:g} GHz" if d.get("f0_ghz") else "—",
                mode=d.get("mode") or ("tune" if tune else "solve"),
                result=result,
                s11_f0=s11,
            )
        )
    return out


class RunsPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("page")
        self.runs: list[RunInfo] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 24)
        outer.setSpacing(14)
        outer.addWidget(page_header("Runs", "Every run in the projects folder, newest first."))
        card = Card()
        self.where = label("", "hint")
        card.body.addWidget(self.where)
        self.table = table(["Date", "Design", "Frequency", "Mode", "Result", "S11 at f0", "Folder"], align_right=[5])
        self.table.itemSelectionChanged.connect(self._selection)
        self.table.doubleClicked.connect(lambda _: self.open("report.html"))
        card.body.addWidget(self.table, 1)
        self.empty = label(
            "No runs yet. Build, solve or tune an antenna on the Design page; its results appear here.", "hint"
        )
        card.body.addWidget(self.empty)
        self.report_btn = QPushButton("Open report")
        self.report_btn.setObjectName("primary")
        self.folder_btn = QPushButton("Open folder")
        self.hfss_btn = QPushButton("Open in HFSS")
        self.hfss_btn.setToolTip("Open the design in the AEDT desktop, to look at it and edit it")
        refresh = QPushButton("Refresh")
        self.report_btn.clicked.connect(lambda: self.open("report.html"))
        self.folder_btn.clicked.connect(lambda: self.open(""))
        self.hfss_btn.clicked.connect(self._open_hfss)
        refresh.clicked.connect(self.refresh)
        card.body.addWidget(row(self.report_btn, self.folder_btn, self.hfss_btn, refresh))
        outer.addWidget(card, 1)
        self.refresh()

    def refresh(self) -> None:
        projects = Path(load_settings().projects.dir)
        self.where.setText(f"Projects folder: {projects}")
        self.runs = read_runs(projects) if projects.is_dir() else []
        fill(self.table, [[r.started, r.design, r.f0, r.mode, r.result, r.s11_f0, r.folder.name] for r in self.runs])
        self.table.setVisible(bool(self.runs))
        self.empty.setVisible(not self.runs)
        self._selection()

    def selected(self) -> RunInfo | None:
        rows = self.table.selectionModel().selectedRows()
        return self.runs[rows[0].row()] if rows else None

    def _selection(self) -> None:
        r = self.selected()
        self.report_btn.setEnabled(r is not None and (r.folder / "report.html").exists())
        self.folder_btn.setEnabled(r is not None)
        self.hfss_btn.setEnabled(r is not None and any(r.folder.glob("*.aedt")))

    def open(self, name: str) -> None:
        r = self.selected()
        if r is not None:
            target = r.folder / name if name else r.folder
            if target.exists():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _open_hfss(self) -> None:
        r = self.selected()
        if r is not None:
            open_in_hfss(self, r.folder)

    def showEvent(self, event: Any) -> None:  # noqa: N802 (Qt's name); refresh whenever shown
        self.refresh()
        super().showEvent(event)


__all__ = ["RunInfo", "RunsPage", "read_runs"]
