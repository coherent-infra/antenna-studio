"""Designer: choose an antenna and its inputs, preview the starting design, and build, solve or tune it.

The form is built from each antenna's parameter model (``AntennaDefinition.Params``), so every
built-in type, and any plug-in, gets its fields without code here.
"""

from __future__ import annotations

import re
import tempfile
import typing
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from antenna_studio import verification
from antenna_studio.config.settings import load_settings
from antenna_studio.core import registry
from antenna_studio.core.antenna import AntennaDefinition, SubstrateUse
from antenna_studio.core.errors import AntennaStudioError
from antenna_studio.gui.widgets import Badge, Card, FitImage, JobBridge, fill, label, page_header, row, table
from antenna_studio.jobs import Event, Job, JobState
from antenna_studio.jobs.runner import run_build
from antenna_studio.materials import substrates as catalogue

FREE_SPACE = "None (free space)"
CUSTOM = "Custom"
_SOLVE = re.compile(r"\bsolve (\d+)\b")


def _bounds(field: Any) -> tuple[float | None, float | None]:
    lo = hi = None
    for m in field.metadata:
        for attr in ("ge", "gt"):
            if getattr(m, attr, None) is not None:
                lo = getattr(m, attr)
        for attr in ("le", "lt"):
            if getattr(m, attr, None) is not None:
                hi = getattr(m, attr)
    return lo, hi


class ParamField:
    """One antenna parameter as a widget: a list of choices, a bounded number, or an optional number."""

    def __init__(self, name: str, field: Any) -> None:
        self.name = name
        ann = field.annotation
        args = typing.get_args(ann)
        self.optional = type(None) in args
        base = next((a for a in args if a is not type(None)), ann) if self.optional else ann
        lo, hi = _bounds(field)
        self.widget: QWidget
        if typing.get_origin(base) is typing.Literal:
            box = QComboBox()
            for choice in typing.get_args(base):
                box.addItem(str(choice), choice)
            if field.default is not None:
                box.setCurrentIndex(box.findData(field.default))
            self.widget = box
        elif self.optional:
            edit = QLineEdit()
            edit.setPlaceholderText("default")
            self.widget = edit
        elif base is int:
            spin = QSpinBox()
            spin.setRange(int(lo if lo is not None else 0), int(hi if hi is not None else 10_000))
            spin.setValue(int(field.default))
            self.widget = spin
        else:
            dspin = QDoubleSpinBox()
            dspin.setDecimals(3)
            dspin.setRange(float(lo if lo is not None else -1e6), float(hi if hi is not None else 1e6))
            dspin.setValue(float(field.default))
            self.widget = dspin
        self.label = (field.description or name).split(";")[0]
        self.widget.setToolTip(field.description or name)

    def value(self) -> Any:
        w = self.widget
        if isinstance(w, QComboBox):
            return w.currentData()
        if isinstance(w, QLineEdit):
            text = w.text().strip()
            return float(text) if text else None
        if isinstance(w, QSpinBox):
            return w.value()
        assert isinstance(w, QDoubleSpinBox)
        return w.value()

    def changed_signal(self) -> Any:
        w = self.widget
        if isinstance(w, QComboBox):
            return w.currentIndexChanged
        if isinstance(w, QLineEdit):
            return w.textChanged
        return w.valueChanged  # type: ignore[attr-defined]


class DesignPage(QWidget):
    def __init__(self, bridge: JobBridge, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("page")
        self.bridge = bridge
        self.target: Any = run_build  # the job's function (replaced in tests)
        self.job: Job | None = None
        self.params: list[ParamField] = []
        self.preview_dir = Path(tempfile.mkdtemp(prefix="antenna-studio-preview-"))
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(350)
        self._debounce.timeout.connect(self.refresh_preview)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 24)
        outer.setSpacing(14)
        outer.addWidget(
            page_header("Design", "Choose an antenna and its inputs; the starting design updates as you type.")
        )
        cols = QHBoxLayout()
        cols.setSpacing(16)
        outer.addLayout(cols, 1)

        # ---- inputs
        form_card = Card("Inputs")
        form_card.setFixedWidth(360)
        self.antenna = QComboBox()
        for d in sorted(registry.all_antennas(), key=lambda x: (x.family.value, x.label)):
            self.antenna.addItem(d.label, d.key)
        self.summary = label("", "hint")
        self.f0 = QDoubleSpinBox()
        self.f0.setDecimals(4)
        self.f0.setRange(0.05, 300.0)
        self.f0.setSuffix(" GHz")
        self.f0.setValue(2.45)
        self.f0_hint = label("", "hint")
        self.substrate = QComboBox()
        self.h = QDoubleSpinBox()
        self.h.setDecimals(3)
        self.h.setRange(0.05, 50.0)
        self.h.setSuffix(" mm")
        self.h.setValue(1.6)
        self.er = QDoubleSpinBox()
        self.er.setDecimals(2)
        self.er.setRange(1.01, 100.0)
        self.tand = QDoubleSpinBox()
        self.tand.setDecimals(4)
        self.tand.setRange(0.0, 0.5)
        self.form = QFormLayout()
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.form.setVerticalSpacing(10)
        self.form.setHorizontalSpacing(12)
        form_card.body.addWidget(self._field("Antenna", self.antenna))
        form_card.body.addWidget(self.summary)
        form_card.body.addWidget(self._field("Design frequency", self.f0))
        form_card.body.addWidget(self.f0_hint)
        self.sub_box = QWidget()
        sub = QVBoxLayout(self.sub_box)
        sub.setContentsMargins(0, 0, 0, 0)
        sub.setSpacing(10)
        sub.addWidget(self._field("Substrate", self.substrate))
        sub.addWidget(
            row(
                self._field("Thickness", self.h),
                self._field("εr", self.er),
                self._field("tan δ", self.tand),
                stretch_last=True,
            )
        )
        form_card.body.addWidget(self.sub_box)
        self.params_box = QWidget()
        self.params_layout = QVBoxLayout(self.params_box)
        self.params_layout.setContentsMargins(0, 0, 0, 0)
        self.params_layout.setSpacing(10)
        form_card.body.addWidget(self.params_box)
        self.verif = Badge()
        form_card.body.addWidget(row(self.verif))
        self.error = label("", "error")
        form_card.body.addWidget(self.error)
        form_card.body.addStretch(1)
        self.build_btn = QPushButton("Build")
        self.solve_btn = QPushButton("Solve")
        self.tune_btn = QPushButton("Tune")
        self.tune_btn.setObjectName("primary")
        for b, mode in ((self.build_btn, "build"), (self.solve_btn, "solve"), (self.tune_btn, "tune")):
            b.clicked.connect(lambda _=False, m=mode: self.start(m))
            b.setMinimumWidth(92)
        form_card.body.addWidget(row(self.build_btn, self.solve_btn, self.tune_btn))
        cols.addWidget(form_card)

        # ---- preview and run
        right = QVBoxLayout()
        right.setSpacing(16)
        cols.addLayout(right, 1)
        preview = Card("Starting design")
        prow = QHBoxLayout()
        prow.setSpacing(14)
        self.figure = FitImage()
        prow.addWidget(self.figure, 3)
        self.dims = table(["Quantity", "Value"], align_right=[1])
        prow.addWidget(self.dims, 2)
        preview.body.addLayout(prow, 1)
        self.notes = label("", "note")
        preview.body.addWidget(self.notes)
        right.addWidget(preview, 3)

        run = Card("Run")
        self.status = Badge("Ready", "neutral")
        self.step = label("", "hint", wrap=False)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.setEnabled(False)
        run.body.addWidget(row(self.status, self.step, stretch_last=False))
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.setRange(0, 1)
        run.body.addWidget(self.progress)
        self.console = QPlainTextEdit()
        self.console.setObjectName("console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(5000)
        run.body.addWidget(self.console, 1)
        self.result = label("", "hint")
        self.open_report = QPushButton("Open report")
        self.open_folder = QPushButton("Open folder")
        self.open_report.setEnabled(False)
        self.open_folder.setEnabled(False)
        self.open_report.clicked.connect(lambda: self._open("report.html"))
        self.open_folder.clicked.connect(lambda: self._open(""))
        run.body.addWidget(self.result)
        run.body.addWidget(row(self.open_report, self.open_folder, self.cancel_btn))
        right.addWidget(run, 2)

        self.run_dir: Path | None = None
        self.antenna.currentIndexChanged.connect(self._antenna_changed)
        self.substrate.currentIndexChanged.connect(self._substrate_changed)
        for w in (self.f0, self.h, self.er, self.tand):
            w.valueChanged.connect(self._debounce.start)
        bridge.job_event.connect(self._on_event)
        bridge.done.connect(self._on_done)
        self.antenna.setCurrentIndex(max(0, self.antenna.findData("patch")))
        self._antenna_changed()

    # ------------------------------------------------------------------ form
    def _field(self, text: str, widget: QWidget) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addWidget(label(text, "fieldLabel", wrap=False))
        lay.addWidget(widget)
        return box

    @property
    def definition(self) -> AntennaDefinition:
        return registry.get(self.antenna.currentData())

    def _antenna_changed(self) -> None:
        d = self.definition
        self.summary.setText(d.summary)
        self.f0_hint.setText(f"f0 is the {d.f0_meaning}.")
        self.substrate.blockSignals(True)
        self.substrate.clear()
        if d.substrate_use is SubstrateUse.OPTIONAL:
            self.substrate.addItem(FREE_SPACE)
        if d.substrate_use is not SubstrateUse.NONE:
            for name in catalogue.CATALOGUE:
                self.substrate.addItem(name)
            self.substrate.addItem(CUSTOM)
        if d.substrate_use is SubstrateUse.REQUIRED:
            self.substrate.setCurrentIndex(max(0, self.substrate.findText("FR4")))
        self.substrate.blockSignals(False)
        self.sub_box.setVisible(d.substrate_use is not SubstrateUse.NONE)
        while self.params_layout.count():
            item = self.params_layout.takeAt(0)
            old = item.widget() if item is not None else None
            if old is not None:
                old.deleteLater()
        self.params = [ParamField(k, f) for k, f in d.Params.model_fields.items()]
        for p in self.params:
            self.params_layout.addWidget(self._field(p.label, p.widget))
            p.changed_signal().connect(self._debounce.start)
        self._substrate_changed()

    def _substrate_changed(self) -> None:
        name = self.substrate.currentText()
        free = name in ("", FREE_SPACE)
        custom = name == CUSTOM
        self.h.setEnabled(not free)
        self.er.setEnabled(custom)
        self.tand.setEnabled(custom)
        if not free and not custom:
            s = catalogue.get(name)
            for w, v in ((self.er, s.er), (self.tand, s.tand)):
                w.blockSignals(True)
                w.setValue(v)
                w.blockSignals(False)
            if s.common_thicknesses_mm and self.h.value() not in s.common_thicknesses_mm:
                self.h.setValue(s.common_thicknesses_mm[0])
        self._debounce.start()

    def request(self) -> Any:
        d = self.definition
        kw: dict[str, Any] = {"f0": self.f0.value()}
        name = self.substrate.currentText()
        if d.substrate_use is not SubstrateUse.NONE and name not in ("", FREE_SPACE):
            kw.update(substrate=name, h=self.h.value())
            if name == CUSTOM:
                kw.update(er=self.er.value(), tand=self.tand.value())
        for p in self.params:
            v = p.value()
            if v is not None:
                kw[p.name] = v
        return d.request(**kw)

    # ------------------------------------------------------------------ preview
    def refresh_preview(self) -> None:
        from antenna_studio.reporting.figures import geometry_figure

        d = self.definition
        try:
            req = self.request()
            syn = d.synthesize(req)
        except (AntennaStudioError, ValueError) as e:
            self.error.setText(str(e))
            self._set_buttons()
            return
        self.error.setText("")
        fill(self.dims, [quantity_row(k, v) for k, v in syn.items()])
        self.notes.setText("\n".join(f"Note: {n}" for n in syn.notes))
        check = verification.lookup(d.variant(req)) if d.can_build else None
        if check is None:
            self.verif.set("No HFSS model yet", "neutral")
        else:
            self.verif.set("HFSS-verified" if check.status == "verified" else "Unverified in HFSS", check.status)
            self.verif.setToolTip(check.detail)
        if d.can_build:
            try:
                model = d.model(req)
                path, _ = geometry_figure(model, {}, self.preview_dir / "geometry.png")
                self.figure.set_image(str(path))
            except Exception as e:  # a preview problem must not block the form
                self.figure.clear_image(f"No preview: {e}")
        else:
            self.figure.clear_image("This antenna has no HFSS model yet.")
        self._set_buttons()

    # ------------------------------------------------------------------ runs
    def _set_buttons(self) -> None:
        running = self.job is not None and not self.job.state.done
        ok = self.definition.can_build and not self.error.text()
        for b in (self.build_btn, self.solve_btn, self.tune_btn):
            b.setEnabled(ok and not running)
        self.cancel_btn.setEnabled(running)

    def start(self, mode: str) -> None:
        try:
            req = self.request()
        except (AntennaStudioError, ValueError) as e:
            self.error.setText(str(e))
            return
        settings = load_settings()
        self.console.clear()
        self.result.setText("")
        self.run_dir = None
        self.open_report.setEnabled(False)
        self.open_folder.setEnabled(False)
        self.status.set(f"{mode.capitalize()} running", "running")
        self.step.setText("")
        self.progress.setRange(0, 0)
        self.job = self.bridge.submit(self.target, req, settings, mode, label=f"{self.definition.label} {mode}")
        self._set_buttons()

    def cancel(self) -> None:
        if self.job is not None and not self.job.state.done:
            self.bridge.cancel(self.job.id)
            self.step.setText("Stopping after the current solve...")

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
        if job.state is JobState.FINISHED:
            s = job.result or {}
            tune = s.get("tuning")
            if tune:
                self.status.set(
                    "Targets met" if tune["success"] else "Targets not met", "met" if tune["success"] else "not_met"
                )
            else:
                self.status.set(f"{s.get('mode', 'run').capitalize()} finished", "met")
            self.result.setText(_result_text(s))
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
        self._set_buttons()

    def _open(self, name: str) -> None:
        if self.run_dir is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.run_dir / name if name else self.run_dir)))


_UNITS = {"_mm": "mm", "_ohm": "Ω", "_ghz": "GHz", "_dbi": "dBi", "_db": "dB", "_deg": "°", "_pct": "%", "_pf": "pF"}


def quantity_row(key: str, value: float) -> list[str]:
    """A synthesis quantity as (name, value with its unit): ``R_edge_ohm`` -> (``R_edge``, ``306.8 Ω``)."""
    for suffix, unit in _UNITS.items():
        if key.endswith(suffix):
            return [key.removesuffix(suffix), f"{value:.4g} {unit}".replace("-", "−")]
    return [key, f"{value:.4g}".replace("-", "−")]


def _result_text(s: dict[str, Any]) -> str:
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
    parts.append(f"run folder {Path(s['project']).parent.name}" if s.get("project") else "")
    return " · ".join(p for p in parts if p)


__all__ = ["DesignPage"]
