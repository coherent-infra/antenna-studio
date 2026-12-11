"""The main window: a sidebar of pages, the pages, and a status bar naming the AEDT installation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import antenna_studio
from antenna_studio.gui.pages.assistant import AssistantPage
from antenna_studio.gui.pages.custom import CustomPage
from antenna_studio.gui.pages.design import DesignPage
from antenna_studio.gui.pages.project import ProjectPage
from antenna_studio.gui.pages.runs import RunsPage
from antenna_studio.gui.pages.settings import SettingsPage
from antenna_studio.gui.updates import UpdateBanner, UpdateChecker
from antenna_studio.gui.widgets import JobBridge, label


class MainWindow(QMainWindow):
    def __init__(self, config_file: Path | None = None) -> None:
        super().__init__()
        self.setWindowTitle("Antenna Studio")
        self.resize(1280, 820)
        self.bridge = JobBridge(parent=self)
        self.design = DesignPage(self.bridge)
        self.project = ProjectPage(self.bridge)
        self.custom = CustomPage(self.bridge)
        self.assistant = AssistantPage()
        self.runs = RunsPage()
        self.settings = SettingsPage(config_file)

        root = QWidget()
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(196)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(0, 0, 0, 12)
        side.setSpacing(2)
        side.addWidget(label("Antenna Studio", "brand", wrap=False))
        side.addWidget(label(f"Version {antenna_studio.__version__}", "brandSub", wrap=False))
        self.stack = QStackedWidget()
        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        pages = (
            ("Design", self.design),
            ("Tune project", self.project),
            ("Custom", self.custom),
            ("Assistant", self.assistant),
            ("Runs", self.runs),
            ("Settings", self.settings),
        )
        for i, (name, page) in enumerate(pages):
            btn = QPushButton(name)
            btn.setObjectName("nav")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, n=i: self.stack.setCurrentIndex(n))
            self.nav.addButton(btn, i)
            side.addWidget(btn)
            self.stack.addWidget(page)
        side.addStretch(1)
        lay.addWidget(sidebar)
        self.banner = UpdateBanner()
        main = QWidget()
        main_lay = QVBoxLayout(main)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)
        main_lay.addWidget(self.banner)
        main_lay.addWidget(self.stack, 1)
        lay.addWidget(main, 1)
        self.setCentralWidget(root)
        self.nav.button(0).setChecked(True)
        self.stack.currentChanged.connect(lambda i: self.nav.button(i).setChecked(True))
        self.statusBar().showMessage(self._aedt_status())
        self.assistant.spec_ready.connect(self._open_spec)
        self.settings.update_found.connect(self.banner.show_release)
        self.checker = UpdateChecker(self)
        self.checker.done.connect(self.banner.show_release)
        from antenna_studio.config.settings import load_settings

        if load_settings(config_file).updates.check:
            self.checker.start()

    def _open_spec(self, text: str) -> None:
        """A specification from the assistant opens, unsaved, in the Custom page."""
        self.custom.open_text(text)
        self.stack.setCurrentWidget(self.custom)

    def _aedt_status(self) -> str:
        from antenna_studio.config.settings import load_settings
        from antenna_studio.core.errors import AntennaStudioError
        from antenna_studio.solver.aedt import discovery

        s = load_settings()
        try:
            inst = discovery.select_install(
                discovery.find_installs(explicit_root=s.aedt.root), s.aedt.version, s.aedt.student
            )
        except AntennaStudioError as e:
            return f"AEDT: {e}"
        edition = " Student" if inst.student and "student" not in inst.release.lower() else ""
        return f"AEDT {inst.release}{edition} · {inst.root}"

    def closeEvent(self, event: Any) -> None:  # noqa: N802 (Qt's name)
        self.bridge.shutdown()  # cancel a running job; AEDT closes cleanly between solves
        super().closeEvent(event)


__all__ = ["MainWindow"]
