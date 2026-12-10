"""Tune project: tune the variables of your own HFSS project (``antenna-studio tune-project``), on a copy.

The project is read without HFSS (``core.aedt_file``): its designs, setups, ports and variables fill
the form, and nothing starts AEDT until Tune is pressed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from antenna_studio.config.settings import load_settings
from antenna_studio.core.aedt_file import DesignInfo, ProjectInfo, read_project, split_value
from antenna_studio.gui.run_panel import RunPanel
from antenna_studio.gui.widgets import Card, JobBridge, field, label, page_header, row, table
from antenna_studio.jobs.runner import run_project

FIRST = "(first in the design)"
AUTO = ""


def _spin(lo: float, hi: float, value: float, decimals: int = 4, suffix: str = "") -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setDecimals(decimals)
    s.setRange(lo, hi)
    s.setValue(value)
    if suffix:
        s.setSuffix(f" {suffix}")
    return s


class VariableRow:
    """One design variable in the table: tune it or not, its role, and its range."""

    def __init__(self, name: str, raw: str) -> None:
        self.name = name
        self.raw = raw
        parsed = split_value(raw)
        self.value: float | None = parsed[0] if parsed else None
        self.unit: str = parsed[1] if parsed else ""
        self.tune = QCheckBox()
        self.role = QComboBox()
        self.role.addItem("Shape", False)
        self.role.addItem("Frequency", True)
        self.role.setMinimumWidth(128)
        self.role.setToolTip("Frequency: its size sets the resonance (scaled with f). Shape: searched for the match.")
        span = abs(self.value) * 0.3 if self.value else 1.0
        v = self.value or 0.0
        self.lo = _spin(-1e6, 1e6, v - span, suffix=self.unit)
        self.hi = _spin(-1e6, 1e6, v + span, suffix=self.unit)
        tunable = self.value is not None
        self.lo.setMaximumWidth(140)
        self.hi.setMaximumWidth(140)
        for widget in (self.tune, self.role, self.lo, self.hi):
            widget.setEnabled(tunable)
        self.shown = f"{self.value:.6g} {self.unit}".strip() if tunable else raw
        if not tunable:
            self.tune.setToolTip("an expression of other variables: tune those instead")
        self._sync()
        self.tune.toggled.connect(self._sync)

    def _sync(self) -> None:
        on = self.tune.isChecked()
        for w in (self.role, self.lo, self.hi):
            w.setEnabled(on)

    def spec(self) -> Any:
        from antenna_studio.workflows import TunedVarSpec

        return TunedVarSpec(self.name, bool(self.role.currentData()), self.lo.value(), self.hi.value())


class ProjectPage(QWidget):
    def __init__(self, bridge: JobBridge, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("page")
        self.target: Any = run_project  # the job's function (replaced in tests)
        self.info: ProjectInfo | None = None
        self.rows: list[VariableRow] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 24)
        outer.setSpacing(14)
        outer.addWidget(
            page_header(
                "Tune project",
                "Tune the variables of your own HFSS project. Antenna Studio "
                "works on a copy; your file is never changed.",
            )
        )
        cols = QHBoxLayout()
        cols.setSpacing(16)
        outer.addLayout(cols, 1)

        form = Card("Project")
        form.setFixedWidth(360)
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setPlaceholderText("choose an .aedt file")
        browse = QPushButton("Browse")
        browse.clicked.connect(self.browse)
        pick = QWidget()
        pl = QHBoxLayout(pick)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(self.path, 1)
        pl.addWidget(browse)
        self.design = QComboBox()
        self.contents = label("", "hint")
        self.f0 = _spin(0.05, 300.0, 2.45, suffix="GHz")
        self.band = QCheckBox("Match a band instead of f0")
        self.lo = _spin(0.05, 300.0, 2.4, suffix="GHz")
        self.hi = _spin(0.05, 300.0, 2.5, suffix="GHz")
        self.target_db = _spin(-40.0, -3.0, -10.0, decimals=1, suffix="dB")
        self.max_solves = QSpinBox()
        self.max_solves.setRange(1, 60)
        self.max_solves.setValue(20)
        self.setup = QComboBox()
        self.port = QLineEdit()
        self.port.setPlaceholderText("found from the design")
        self.keep_adaptive = QCheckBox("Keep the setup's own adaptive frequency")
        for w in (
            field("Project file", pick),
            field("Design", self.design),
            self.contents,
            field("Design frequency", self.f0),
            self.band,
            row(field("Band from", self.lo), field("to", self.hi), stretch_last=True),
            row(field("S11 target", self.target_db), field("Most solves", self.max_solves), stretch_last=True),
            field("Setup", self.setup),
            field("Port", self.port),
            self.keep_adaptive,
        ):
            form.body.addWidget(w)
        self.error = label("", "error")
        form.body.addWidget(self.error)
        form.body.addStretch(1)
        self.tune_btn = QPushButton("Tune")
        self.tune_btn.setObjectName("primary")
        self.tune_btn.setMinimumWidth(92)
        self.tune_btn.clicked.connect(self.start)
        form.body.addWidget(row(self.tune_btn))
        cols.addWidget(form)

        right = QVBoxLayout()
        right.setSpacing(16)
        cols.addLayout(right, 1)
        vars_card = Card("Variables to tune")
        vars_card.body.addWidget(
            label(
                'Tick the variables to tune. Role "Frequency": its size sets the resonance, so it is scaled with f. '
                '"Shape": searched for the match.',
                "hint",
            )
        )
        self.table = table(["Tune", "Variable", "Value", "Role", "Min", "Max"])
        vars_card.body.addWidget(self.table, 1)
        right.addWidget(vars_card, 3)
        self.run = RunPanel(bridge)
        self.run.busy_changed.connect(lambda _: self._set_buttons())
        right.addWidget(self.run, 2)

        self.design.currentIndexChanged.connect(self._design_changed)
        self.band.toggled.connect(self._band_changed)
        self._band_changed()
        self._set_buttons()

    # ------------------------------------------------------------------ project
    def browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "HFSS project", str(Path.home()), "HFSS projects (*.aedt)")
        if path:
            self.load(Path(path))

    def load(self, path: Path) -> None:
        try:
            self.info = read_project(path)
        except OSError as e:
            self.error.setText(f"Could not read {path.name}: {e}")
            return
        self.path.setText(path.name)
        self.path.setCursorPosition(0)
        self.path.setToolTip(str(path))
        self.error.setText("" if self.info.designs else f"{path.name} has no HFSS design.")
        self.design.blockSignals(True)
        self.design.clear()
        for d in self.info.designs:
            self.design.addItem(d.name)
        self.design.blockSignals(False)
        self._design_changed()

    def _current(self) -> DesignInfo | None:
        return self.info.design(self.design.currentText()) if self.info and self.design.count() else None

    def _design_changed(self) -> None:
        d = self._current()
        self.setup.clear()
        self.setup.addItem(FIRST, None)
        self.rows = []
        if d is None:
            self.table.setRowCount(0)
            self.contents.setText("")
            self._set_buttons()
            return
        for name in d.setups:
            self.setup.addItem(name, name)
        ports = ", ".join(d.ports) or "none found"
        setups = ", ".join(d.setups) or "none (one is added at f0)"
        self.contents.setText(f"{d.solution or 'HFSS'} · setups: {setups} · ports: {ports}")
        variables = dict(d.variables)
        if self.info is not None:
            variables.update(self.info.variables)  # project variables ($name) can be tuned too
        self.rows = [VariableRow(k, v) for k, v in variables.items()]
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            box = QWidget()
            bl = QHBoxLayout(box)
            bl.setContentsMargins(10, 0, 0, 0)
            bl.addWidget(r.tune)
            self.table.setCellWidget(i, 0, box)
            for j, text in ((1, r.name), (2, r.shown)):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i, j, item)
            self.table.setCellWidget(i, 3, r.role)
            self.table.setCellWidget(i, 4, r.lo)
            self.table.setCellWidget(i, 5, r.hi)
            r.tune.toggled.connect(lambda _=False: self._set_buttons())
        self.table.resizeColumnsToContents()
        self.table.resizeRowsToContents()
        self._set_buttons()

    def _band_changed(self) -> None:
        on = self.band.isChecked()
        self.lo.setEnabled(on)
        self.hi.setEnabled(on)

    # ------------------------------------------------------------------ run
    def request(self) -> Any:
        from antenna_studio.core.errors import DesignInputError
        from antenna_studio.workflows import ProjectRequest

        if self.info is None or self._current() is None:
            raise DesignInputError("choose a project with an HFSS design")
        chosen = [r.spec() for r in self.rows if r.tune.isChecked()]
        if not chosen:
            raise DesignInputError("tick at least one variable to tune")
        for v in chosen:
            if not v.lo < v.hi:
                raise DesignInputError(f"{v.name}: the minimum must be below the maximum")
        band = (self.lo.value(), self.hi.value()) if self.band.isChecked() else None
        if band and not band[0] < band[1]:
            raise DesignInputError("the band must run from low to high")
        return ProjectRequest(
            path=self.info.path,
            f0_ghz=self.f0.value(),
            variables=tuple(chosen),
            design=self.design.currentText(),
            setup=self.setup.currentData(),
            port=self.port.text().strip() or None,
            band_ghz=band,
            target_db=self.target_db.value(),
            max_solves=self.max_solves.value(),
            keep_adaptive=self.keep_adaptive.isChecked(),
        )

    def _set_buttons(self) -> None:
        ready = self.info is not None and any(r.tune.isChecked() for r in self.rows)
        self.tune_btn.setEnabled(ready and not self.run.busy)

    def start(self) -> None:
        from antenna_studio.core.errors import AntennaStudioError

        try:
            req = self.request()
        except AntennaStudioError as e:
            self.error.setText(str(e))
            return
        self.error.setText("")
        self.run.start(self.target, req, load_settings(), title="Tune running", label=f"tune {req.path.name}")


__all__ = ["ProjectPage", "VariableRow"]
