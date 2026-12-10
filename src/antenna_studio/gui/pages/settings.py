"""Settings: the AEDT installation, where runs go, and the assistant's provider. Saved to config.toml."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from antenna_studio.config import paths
from antenna_studio.config.settings import load_settings, save_settings
from antenna_studio.gui.widgets import Card, fill, label, page_header, row, table


class SettingsPage(QWidget):
    def __init__(self, config_file: Path | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("page")
        self.config_file = config_file
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 24)
        outer.setSpacing(14)
        outer.addWidget(page_header("Settings", f"Saved to {config_file or paths.config_file()}"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        inner.setObjectName("page")
        inner.setMaximumWidth(860)  # a readable column, not the whole window
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)

        aedt = Card("Ansys Electronics Desktop")
        self.installs = table(["Release", "Edition", "Folder"])
        self.installs.setProperty("fit_rows", True)
        aedt.body.addWidget(self.installs)
        self.version = QComboBox()
        self.headless = QCheckBox("Run AEDT without its window (servers, clusters)")
        aedt.body.addWidget(self._field("Version to use", self.version))
        aedt.body.addWidget(self.headless)
        lay.addWidget(aedt)

        proj = Card("Runs")
        self.projects = QLineEdit()
        browse = QPushButton("Browse")
        browse.clicked.connect(self._browse)
        pick = QWidget()
        pl = QHBoxLayout(pick)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(self.projects, 1)
        pl.addWidget(browse)
        self.min_free = QDoubleSpinBox()
        self.min_free.setRange(0, 500)
        self.min_free.setSuffix(" GB")
        self.open_browser = QCheckBox("Open the design report when a run ends")
        proj.body.addWidget(self._field("Projects folder", pick))
        proj.body.addWidget(self._field("Refuse to start below this much free disk space", self.min_free))
        proj.body.addWidget(self.open_browser)
        lay.addWidget(proj)

        ai = Card("AI design assistant")
        self.provider = QComboBox()
        self.model = QLineEdit()
        self.model.setPlaceholderText("the provider's default")
        self.base_url = QLineEdit()
        self.base_url.setPlaceholderText("only for OpenAI-compatible endpoints")
        set_key = QPushButton("Save API key")
        set_key.clicked.connect(self._set_key)
        self.key_state = label("", "hint")
        ai.body.addWidget(self._field("Provider", self.provider))
        ai.body.addWidget(self._field("Model", self.model))
        ai.body.addWidget(self._field("Endpoint URL", self.base_url))
        ai.body.addWidget(row(set_key, self.key_state))
        lay.addWidget(ai)
        lay.addStretch(1)

        self.saved = label("", "hint", wrap=False)
        save = QPushButton("Save")
        save.setObjectName("primary")
        save.clicked.connect(self.save)
        outer.addWidget(row(save, self.saved))
        self.provider.currentIndexChanged.connect(self._key_state)
        self.load()

    def _field(self, text: str, widget: QWidget) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addWidget(label(text, "fieldLabel", wrap=False))
        lay.addWidget(widget)
        return box

    def load(self) -> None:
        from antenna_studio.assistant.providers import PROVIDERS
        from antenna_studio.solver.aedt import discovery

        s = load_settings(self.config_file)
        installs = discovery.find_installs(explicit_root=s.aedt.root)
        fill(self.installs, [[i.release.replace(" Student", ""), _edition(i.student), str(i.root)] for i in installs])
        self.version.clear()
        self.version.addItem("Newest installed", None)
        for i in installs:
            self.version.addItem(i.release, i.version)
        idx = self.version.findData(s.aedt.version)
        self.version.setCurrentIndex(max(0, idx))
        self.headless.setChecked(s.aedt.non_graphical)
        self.projects.setText(str(s.projects.dir))
        self.min_free.setValue(s.projects.min_free_gb)
        self.open_browser.setChecked(s.reports.open_browser)
        self.provider.clear()
        for k, p in PROVIDERS.items():
            self.provider.addItem(p.label, k)
        self.provider.setCurrentIndex(max(0, self.provider.findData(s.assistant.provider)))
        self.model.setText(s.assistant.model or "")
        self.base_url.setText(s.assistant.base_url or "")
        self._key_state()

    def save(self) -> Path:
        s = load_settings(self.config_file)
        s.aedt.version = self.version.currentData()
        s.aedt.non_graphical = self.headless.isChecked()
        s.projects.dir = Path(self.projects.text().strip() or str(paths.default_projects_dir()))
        s.projects.min_free_gb = self.min_free.value()
        s.reports.open_browser = self.open_browser.isChecked()
        s.assistant.provider = self.provider.currentData()
        s.assistant.model = self.model.text().strip() or None
        s.assistant.base_url = self.base_url.text().strip() or None
        path = save_settings(s, self.config_file)
        self.saved.setText("Saved.")
        return path

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Projects folder", self.projects.text())
        if folder:
            self.projects.setText(folder)

    def _key_state(self) -> None:
        import os

        from antenna_studio.assistant.keys import saved_key
        from antenna_studio.assistant.providers import PROVIDERS

        key = self.provider.currentData()
        if key is None:
            return
        p = PROVIDERS[key]
        if saved_key(key):
            self.key_state.setText("A key is saved in the system keychain.")
        elif p.env_key and os.environ.get(p.env_key):
            self.key_state.setText(f"Using {p.env_key} from the environment.")
        elif key == "anthropic":
            self.key_state.setText("No key saved; a sign-in made with `ant auth login` also works.")
        else:
            self.key_state.setText("No key saved." if p.key_required else "No key needed for a local server.")

    def _set_key(self) -> None:
        from antenna_studio.assistant.keys import save_key
        from antenna_studio.assistant.providers import PROVIDERS

        key = self.provider.currentData()
        text, ok = QInputDialog.getText(self, "API key", f"{PROVIDERS[key].label} API key", QLineEdit.EchoMode.Password)
        if ok and text.strip():
            try:
                save_key(key, text.strip())
            except Exception as e:  # no keychain on this machine, or the "ai" extra missing
                self.key_state.setText(f"Could not save the key: {e}")
                return
            self._key_state()


def _edition(student: bool) -> str:
    return "Student" if student else "Commercial"


__all__ = ["SettingsPage"]
