"""Building blocks shared by the pages: cards, badges, tables, and the bridge to the job runner."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from antenna_studio.gui import theme
from antenna_studio.jobs import Event, Job, JobRunner


class Card(QFrame):
    """A white panel with an optional title; add content to ``body``."""

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(10)
        if title:
            head = QLabel(title)
            head.setObjectName("cardTitle")
            outer.addWidget(head)
        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        outer.addLayout(self.body)


class Badge(QLabel):
    def __init__(self, text: str = "", kind: str = "neutral", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.set(text, kind)

    def set(self, text: str, kind: str = "neutral") -> None:
        self.setText(text)
        self.setStyleSheet(theme.badge_css(kind))
        self.setVisible(bool(text))


class FitImage(QLabel):
    """An image that always fits its space, keeping its aspect ratio, however the window is resized."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._source: QPixmap | None = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(200, 160)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def set_image(self, path: str) -> None:
        self._source = QPixmap(path)
        self._fit()

    def clear_image(self, text: str = "") -> None:
        self._source = None
        self.clear()
        self.setText(text)

    def _fit(self) -> None:
        if self._source is not None and not self._source.isNull():
            self.setPixmap(
                self._source.scaled(
                    self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 (Qt's name)
        self._fit()
        super().resizeEvent(event)


def label(text: str, name: str = "", wrap: bool = True) -> QLabel:
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def field(text: str, widget: QWidget) -> QWidget:
    """A widget with its label above it."""
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    lay.addWidget(label(text, "fieldLabel", wrap=False))
    lay.addWidget(widget)
    return box


def page_header(title: str, subtitle: str) -> QWidget:
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 6)
    lay.setSpacing(2)
    lay.addWidget(label(title, "title", wrap=False))
    lay.addWidget(label(subtitle, "subtitle"))
    return box


def row(*widgets: QWidget, stretch_last: bool = False) -> QWidget:
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    for w in widgets:
        lay.addWidget(w)
    if not stretch_last:
        lay.addStretch(1)
    return box


def table(header: Sequence[str], align_right: Sequence[int] = ()) -> QTableWidget:
    t = QTableWidget(0, len(header))
    t.setHorizontalHeaderLabels(list(header))
    t.verticalHeader().setVisible(False)
    t.setShowGrid(False)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    h = t.horizontalHeader()
    h.setHighlightSections(False)
    h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    h.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    h.setStretchLastSection(True)
    t.setProperty("align_right", list(align_right))
    return t


def fill(t: QTableWidget, rows: Sequence[Sequence[Any]]) -> None:
    right = set(t.property("align_right") or [])
    t.setRowCount(len(rows))
    for i, r in enumerate(rows):
        for j, value in enumerate(r):
            item = QTableWidgetItem("" if value is None else str(value))
            align = Qt.AlignmentFlag.AlignRight if j in right else Qt.AlignmentFlag.AlignLeft
            item.setTextAlignment(align | Qt.AlignmentFlag.AlignVCenter)
            t.setItem(i, j, item)
    t.resizeRowsToContents()
    if t.property("fit_rows"):  # a short list: exactly as tall as its rows
        head = max(t.horizontalHeader().height(), t.horizontalHeader().sizeHint().height())  # before it is shown
        h = head + sum(t.rowHeight(i) for i in range(t.rowCount())) + 6
        t.setFixedHeight(max(h, head + 36))


class JobBridge(QObject):
    """Drives a :class:`JobRunner` from the Qt event loop: polls it on a timer and re-emits its events,
    so a long HFSS run never blocks the window."""

    job_event = Signal(object)  # jobs.Event (not "event": that is QObject.event)
    done = Signal(object)  # the finished jobs.Job

    def __init__(self, runner: JobRunner | None = None, interval_ms: int = 200, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.runner = runner or JobRunner(grace_s=300)
        self._reported: set[int] = set()
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.poll)

    def submit(self, target: Callable[..., Any], *args: Any, label: str = "", **kwargs: Any) -> Job:
        job = self.runner.submit(target, *args, label=label, **kwargs)
        self._timer.start()
        return job

    def cancel(self, job_id: int) -> None:
        self.runner.cancel(job_id)

    def poll(self) -> None:
        for ev in self.runner.poll():
            self.job_event.emit(ev)
        for job in self.runner.jobs.values():
            if job.state.done and job.id not in self._reported:
                self._reported.add(job.id)
                self.done.emit(job)
        if not self.runner.busy:
            self._timer.stop()

    def shutdown(self) -> None:
        self._timer.stop()
        self.runner.shutdown()


__all__ = ["Badge", "Card", "Event", "FitImage", "JobBridge", "field", "fill", "label", "page_header", "row", "table"]
