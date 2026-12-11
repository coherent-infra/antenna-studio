"""The new-version notice: a background check at start and a banner above the pages."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QWidget

import antenna_studio
from antenna_studio import updates
from antenna_studio.gui.widgets import label


class UpdateChecker(QObject):
    """Asks GitHub in a background thread; ``done`` carries the newer Release, or None."""

    done = Signal(object)

    def start(self) -> None:
        threading.Thread(target=self._run, name="update-check", daemon=True).start()

    def _run(self) -> None:
        self.done.emit(updates.check_for_update())  # queued to the GUI thread


def download_link(rel: updates.Release) -> str:
    """The installer itself in the installed app, else the release page."""
    return rel.installer if updates.installed_app() and rel.installer else rel.page


def message(rel: updates.Release) -> str:
    return (
        f"Antenna Studio {rel.version} is available (you have {antenna_studio.__version__}). {updates.how_to_update()}"
    )


class UpdateBanner(QFrame):
    """Hidden until :meth:`show_release`; Download opens the installer or release page, Later hides it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("banner")
        self.release: updates.Release | None = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 8, 12, 8)
        self.text = label("", "bannerText")
        self.download = QPushButton("Download")
        self.download.setObjectName("primary")
        self.notes = QPushButton("What's new")
        self.later = QPushButton("Later")
        lay.addWidget(self.text, 1)
        lay.addWidget(self.notes)
        lay.addWidget(self.download)
        lay.addWidget(self.later)
        self.download.clicked.connect(lambda: self._open(download_link(self.release) if self.release else None))
        self.notes.clicked.connect(lambda: self._open(self.release.page if self.release else None))
        self.later.clicked.connect(self.hide)
        self.hide()

    def show_release(self, rel: updates.Release | None) -> None:
        if rel is None:
            return
        self.release = rel
        self.text.setText(message(rel))
        self.download.setVisible(updates.installed_app())  # pip installs update with pip
        self.show()

    @staticmethod
    def _open(url: str | None) -> None:
        if url:
            QDesktopServices.openUrl(QUrl(url))


__all__ = ["UpdateBanner", "UpdateChecker", "download_link", "message"]
