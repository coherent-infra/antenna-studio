"""A guided form for a custom antenna specification, so nobody has to learn the JSON format first.

The form edits the same specification as the JSON view (docs/custom.md): basics and materials,
variables, shapes, cuts and joins, and ports. It holds the specification as a dict, sends
``changed`` on every edit, and keeps any field it has no control for.
"""

from __future__ import annotations

import copy
import functools
import json
from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from antenna_studio.gui.widgets import Segments, Table, field, label, pointer_cursors, row

SOLIDS = ("box", "cylinder")
SHAPE_KINDS = (  # (type, menu text)
    ("box", "Box (solid block)"),
    ("cylinder", "Cylinder (solid)"),
    ("rectangle", "Rectangle (flat sheet)"),
    ("circle", "Circle (flat sheet)"),
    ("polyline", "Outline (flat sheet from corners)"),
)
KIND_TEXT = {"box": "Box", "cylinder": "Cylinder", "rectangle": "Rectangle", "circle": "Circle", "polyline": "Outline"}
AXES = ("XPos", "XNeg", "YPos", "YNeg", "ZPos", "ZNeg")
AXIS_TEXT = {"XPos": "+X", "XNeg": "−X", "YPos": "+Y", "YNeg": "−Y", "ZPos": "+Z", "ZNeg": "−Z"}
PLANE_SIZE = {"XY": ("dx", "dy"), "YZ": ("dy", "dz"), "ZX": ("dz", "dx")}

BLANK: dict[str, Any] = {
    "name": "My antenna",
    "f0": 2.45,
    "targets": {"s11_db": -10},
    "materials": {},
    "variables": {"h": {"value": 1.6, "description": "substrate thickness"}},
    "objects": [],
    "pec": [],
    "ports": [],
}


# ------------------------------------------------------------------ values
def parse_value(text: str) -> float | str:
    """A number if the text is one, otherwise the expression as written."""
    t = text.strip()
    try:
        v = float(t)
    except ValueError:
        return t
    return int(v) if v.is_integer() and "." not in t and "e" not in t.lower() else v


def show_value(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:g}"
    return "" if v is None else str(v)


def dump_spec(d: dict[str, Any]) -> str:
    """The specification as readable JSON: one variable, shape, cut or port per line."""
    out = []
    for k, v in d.items():
        key = json.dumps(k)
        if k in ("variables", "materials") and isinstance(v, dict) and v:
            inner = ",\n".join(f"    {json.dumps(n)}: {json.dumps(x, ensure_ascii=False)}" for n, x in v.items())
            out.append(f"  {key}: {{\n{inner}\n  }}")
        elif k in ("objects", "operations", "ports") and isinstance(v, list) and v:
            inner = ",\n".join(f"    {json.dumps(x, ensure_ascii=False)}" for x in v)
            out.append(f"  {key}: [\n{inner}\n  ]")
        else:
            out.append(f"  {key}: {json.dumps(v, ensure_ascii=False)}")
    return "{\n" + ",\n".join(out) + "\n}\n"


class ValueEdit(QLineEdit):
    """A field for a number or an expression of variables (``pw/2``, ``fl + 3``)."""

    def __init__(self, value: Any = "", placeholder: str = "", parent: QWidget | None = None) -> None:
        super().__init__(show_value(value), parent)
        self.setPlaceholderText(placeholder)
        self.setToolTip("A number in mm, or an expression of variables, for example pw/2 or fl + 3")

    def value(self) -> float | str:
        return parse_value(self.text())


def _spin(lo: float, hi: float, value: float, suffix: str = "", decimals: int = 3) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    s.setValue(value)
    s.setSuffix(suffix)
    s.setKeyboardTracking(False)
    return s


def _ghost(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("ghost")
    return b


def _edit_table(header: Sequence[str]) -> QTableWidget:
    t = Table(0, len(header))
    t.setHorizontalHeaderLabels(list(header))
    t.verticalHeader().setVisible(False)
    t.setShowGrid(False)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setEditTriggers(
        QAbstractItemView.EditTrigger.DoubleClicked
        | QAbstractItemView.EditTrigger.SelectedClicked
        | QAbstractItemView.EditTrigger.EditKeyPressed
        | QAbstractItemView.EditTrigger.AnyKeyPressed
    )
    h = t.horizontalHeader()
    h.setHighlightSections(False)
    h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    h.setStretchLastSection(True)
    return t


def _cell(t: QTableWidget, r: int, c: int) -> str:
    item = t.item(r, c)
    return item.text().strip() if item is not None else ""


def _check_item(on: bool) -> QTableWidgetItem:
    item = QTableWidgetItem()
    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable)
    item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
    return item


def _drop(w: QWidget) -> None:
    """Take a widget off screen now and delete it soon."""
    w.hide()
    w.setParent(None)
    w.deleteLater()


def _clear(layout: QVBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget() if item is not None else None
        if w is not None:
            _drop(w)


def _scroll(inner: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setFrameShape(QFrame.Shape.NoFrame)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    inner.setObjectName("formPage")
    inner.setStyleSheet("QWidget#formPage { background: transparent; }")
    s.setWidget(inner)
    return s


# ------------------------------------------------------------------ the form
class SpecForm(QWidget):
    changed = Signal()  # the user edited the specification

    SECTIONS = ("Basics", "Variables", "Shapes", "Cuts and joins", "Ports")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.data: dict[str, Any] = copy.deepcopy(BLANK)
        self._loading = False
        self._shape_box: QWidget | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.sections = Segments(self.SECTIONS)
        lay.addWidget(self.sections)
        self.pages = QStackedWidget()
        lay.addWidget(self.pages, 1)
        self.sections.changed.connect(self.pages.setCurrentIndex)
        self.pages.addWidget(_scroll(self._basics()))
        self.pages.addWidget(self._variables())
        self.pages.addWidget(self._shapes())
        self.pages.addWidget(_scroll(self._operations()))
        self.pages.addWidget(_scroll(self._ports()))
        pointer_cursors(self)

    # ------------------------------------------------------------------ in and out
    def set_spec(self, data: dict[str, Any]) -> None:
        """Show ``data`` (a parsed specification; missing parts are filled with defaults)."""
        self._loading = True
        try:
            d = copy.deepcopy(data)
            for k in ("materials", "variables"):
                d[k] = d.get(k) if isinstance(d.get(k), dict) else {}
            for k in ("objects", "operations", "pec", "ports"):
                d[k] = d.get(k) if isinstance(d.get(k), list) else []
            d["targets"] = d.get("targets") if isinstance(d.get("targets"), dict) else {}
            self.data = d
            self._load_basics()
            self._load_variables()
            self._load_shapes()
            self._load_operations()
            self._load_ports()
        finally:
            self._loading = False

    def spec(self) -> dict[str, Any]:
        """The specification as edited, without empty optional parts."""
        d = copy.deepcopy(self.data)
        for k in ("operations", "pec"):
            if not d.get(k):
                d.pop(k, None)
        if not d.get("materials"):
            d.pop("materials", None)
        return d

    def _emit(self) -> None:
        if not self._loading:
            self.changed.emit()

    def sheet_names(self) -> list[str]:
        return [o.get("name", "") for o in self.data["objects"] if o.get("type") not in SOLIDS]

    def shape_names(self) -> list[str]:
        return [o.get("name", "") for o in self.data["objects"]]

    # ------------------------------------------------------------------ basics
    def _basics(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(2, 4, 8, 4)
        lay.setSpacing(12)
        self.name = QLineEdit()
        self.name.setPlaceholderText("used for the run folder and the report")
        self.f0 = _spin(0.05, 300, 2.45, " GHz", 4)
        self.use_band = QCheckBox("Match over a band instead of at one frequency")
        self.band_lo = _spin(0.05, 300, 2.3, " GHz", 4)
        self.band_hi = _spin(0.05, 300, 2.6, " GHz", 4)
        self.s11 = _spin(-40, -3, -10, " dB", 1)
        self.use_gain = QCheckBox("Require a minimum peak gain")
        self.gain = _spin(-30, 40, 5, " dBi", 1)
        self.max_solves = QSpinBox()
        self.max_solves.setRange(1, 60)
        self.max_solves.setValue(20)
        lay.addWidget(field("Name", self.name))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        grid.addWidget(field("Design frequency", self.f0), 0, 0)
        grid.addWidget(field("S11 to reach", self.s11), 0, 1)
        grid.addWidget(field("Most solves when tuning", self.max_solves), 0, 2)
        lay.addLayout(grid)
        lay.addWidget(self.use_band)
        lay.addWidget(row(field("Band low", self.band_lo), field("Band high", self.band_hi)))
        lay.addWidget(self.use_gain)
        lay.addWidget(row(field("Minimum gain", self.gain)))
        lay.addWidget(label("Board materials", "sectionTitle"))
        lay.addWidget(
            label(
                "Dielectrics the solids are made of, quoted at the design frequency. pec (metal) and air "
                "are always available.",
                "hint",
            )
        )
        self.mats = _edit_table(["Name", "εr", "tan δ"])
        self.mats.setMinimumHeight(150)
        lay.addWidget(self.mats)
        add_mat = _ghost("+ Add material")
        del_mat = _ghost("Remove")
        add_mat.clicked.connect(self._add_material)
        del_mat.clicked.connect(lambda: self._remove_row(self.mats, self._read_materials))
        lay.addWidget(row(add_mat, del_mat))
        lay.addStretch(1)
        self.name.textEdited.connect(self._read_basics)
        for s in (self.f0, self.band_lo, self.band_hi, self.s11, self.gain):
            s.valueChanged.connect(self._read_basics)
        self.max_solves.valueChanged.connect(self._read_basics)
        self.use_band.toggled.connect(self._read_basics)
        self.use_gain.toggled.connect(self._read_basics)
        self.mats.itemChanged.connect(lambda _: self._read_materials())
        return w

    def _load_basics(self) -> None:
        d = self.data
        self.name.setText(str(d.get("name", "")))
        self.f0.setValue(float(d.get("f0") or 2.45))
        band = d.get("band")
        self.use_band.setChecked(isinstance(band, list | tuple) and len(band) == 2)
        if self.use_band.isChecked():
            self.band_lo.setValue(float(band[0]))  # type: ignore[index]
            self.band_hi.setValue(float(band[1]))  # type: ignore[index]
        t = d["targets"]
        self.s11.setValue(float(t.get("s11_db", -10)))
        self.use_gain.setChecked(t.get("gain_dbi") is not None)
        if t.get("gain_dbi") is not None:
            self.gain.setValue(float(t["gain_dbi"]))
        self.max_solves.setValue(int(d.get("max_solves", 20)))
        self._band_enabled()
        self.mats.blockSignals(True)
        self.mats.setRowCount(0)
        for n, m in d["materials"].items():
            self._material_row(n, m if isinstance(m, dict) else {})
        self.mats.blockSignals(False)

    def _band_enabled(self) -> None:
        self.band_lo.setEnabled(self.use_band.isChecked())
        self.band_hi.setEnabled(self.use_band.isChecked())
        self.gain.setEnabled(self.use_gain.isChecked())

    def _read_basics(self) -> None:
        if self._loading:
            return
        self._band_enabled()
        d = self.data
        d["name"] = self.name.text()
        d["f0"] = round(self.f0.value(), 6)
        if self.use_band.isChecked():
            d["band"] = [round(self.band_lo.value(), 6), round(self.band_hi.value(), 6)]
        else:
            d.pop("band", None)
        t = d["targets"]
        t["s11_db"] = round(self.s11.value(), 3)
        if self.use_gain.isChecked():
            t["gain_dbi"] = round(self.gain.value(), 3)
        else:
            t.pop("gain_dbi", None)
        if self.max_solves.value() != 20 or "max_solves" in d:
            d["max_solves"] = self.max_solves.value()
        self._emit()

    def _material_row(self, name: str, m: dict[str, Any]) -> None:
        i = self.mats.rowCount()
        self.mats.insertRow(i)
        for j, v in enumerate((name, show_value(m.get("er", 1.0)), show_value(m.get("tand", 0.0)))):
            self.mats.setItem(i, j, QTableWidgetItem(v))

    def _add_material(self) -> None:
        self.mats.blockSignals(True)
        n = 1
        while f"board{n}" in self.data["materials"]:
            n += 1
        self._material_row(f"board{n}", {"er": 3.0, "tand": 0.002})
        self.mats.blockSignals(False)
        self._read_materials()

    def _read_materials(self) -> None:
        mats: dict[str, Any] = {}
        for i in range(self.mats.rowCount()):
            name = _cell(self.mats, i, 0)
            if name:
                mats[name] = {"er": parse_value(_cell(self.mats, i, 1)), "tand": parse_value(_cell(self.mats, i, 2))}
        self.data["materials"] = mats
        self._emit()

    def _remove_row(self, t: QTableWidget, after: Callable[[], None]) -> None:
        i = t.currentRow()
        if i >= 0:
            t.removeRow(i)
            after()

    # ------------------------------------------------------------------ variables
    VAR_COLS = ("Name", "Value", "Tune", "Min", "Max", "Sets frequency", "Description")

    def _variables(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(2, 4, 2, 4)
        lay.setSpacing(10)
        lay.addWidget(
            label(
                "Every dimension is a named variable in mm. A value can be a number or an expression of other "
                "variables (pw + 24, fl/2). Tick Tune for the two to five the tuner may change, with Min < Value < "
                "Max; tick Sets frequency for a size that sets the resonance.",
                "hint",
            )
        )
        self.vars = _edit_table(self.VAR_COLS)
        lay.addWidget(self.vars, 1)
        add = _ghost("+ Add variable")
        remove = _ghost("Remove")
        add.clicked.connect(self._add_variable)
        remove.clicked.connect(lambda: self._remove_row(self.vars, self._read_variables))
        lay.addWidget(row(add, remove))
        self.vars.itemChanged.connect(lambda _: self._read_variables())
        return w

    def _load_variables(self) -> None:
        self.vars.blockSignals(True)
        self.vars.setRowCount(0)
        for n, v in self.data["variables"].items():
            self._variable_row(n, v if isinstance(v, dict) else {"value": v})
        self.vars.blockSignals(False)
        h = self.vars.horizontalHeader()
        for j, width in enumerate((80, 110, 52, 64, 64, 112)):
            h.resizeSection(j, width)

    def _variable_row(self, name: str, v: dict[str, Any]) -> None:
        i = self.vars.rowCount()
        self.vars.insertRow(i)
        cells: list[QTableWidgetItem] = [
            QTableWidgetItem(name),
            QTableWidgetItem(show_value(v.get("value", ""))),
            _check_item(bool(v.get("tune"))),
            QTableWidgetItem(show_value(v.get("min"))),
            QTableWidgetItem(show_value(v.get("max"))),
            _check_item(bool(v.get("freq_scaling"))),
            QTableWidgetItem(str(v.get("description", ""))),
        ]
        extra = {k: x for k, x in v.items() if k == "unit"}  # kept as written
        cells[0].setData(Qt.ItemDataRole.UserRole, extra)
        for j, c in enumerate(cells):
            self.vars.setItem(i, j, c)

    def _add_variable(self) -> None:
        n = 1
        while f"v{n}" in self.data["variables"]:
            n += 1
        self.vars.blockSignals(True)
        self._variable_row(f"v{n}", {"value": 1.0})
        self.vars.blockSignals(False)
        self.vars.setCurrentCell(self.vars.rowCount() - 1, 0)
        first = self.vars.item(self.vars.rowCount() - 1, 0)
        if first is not None:
            self.vars.editItem(first)
        self._read_variables()

    def _read_variables(self) -> None:
        out: dict[str, Any] = {}
        for i in range(self.vars.rowCount()):

            def text(j: int, i: int = i) -> str:
                item = self.vars.item(i, j)
                return item.text().strip() if item else ""

            def ticked(j: int, i: int = i) -> bool:
                item = self.vars.item(i, j)
                return item is not None and item.checkState() == Qt.CheckState.Checked

            name = text(0)
            if not name:
                continue
            v: dict[str, Any] = {"value": parse_value(text(1))}
            head = self.vars.item(i, 0)
            extra = head.data(Qt.ItemDataRole.UserRole) if head is not None else None
            if isinstance(extra, dict):
                v.update(extra)
            for key, j in (("min", 3), ("max", 4)):
                if text(j):
                    v[key] = parse_value(text(j))
            if ticked(2):
                v["tune"] = True
            if ticked(5):
                v["freq_scaling"] = True
            if text(6):
                v["description"] = text(6)
            out[name] = v
        self.data["variables"] = out
        self._emit()

    # ------------------------------------------------------------------ shapes
    def _shapes(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(2, 4, 2, 4)
        lay.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(8)
        self.shape_list = QListWidget()
        self.shape_list.setMinimumWidth(150)
        self.shape_list.setMaximumWidth(180)
        left.addWidget(self.shape_list, 1)
        add = QPushButton("Add shape")
        menu = QMenu(add)
        for kind, text in SHAPE_KINDS:
            menu.addAction(text, functools.partial(self._add_shape, kind))
        add.setMenu(menu)
        dup = _ghost("Duplicate")
        remove = _ghost("Remove")
        dup.clicked.connect(self._duplicate_shape)
        remove.clicked.connect(self._remove_shape)
        left.addWidget(add)
        left.addWidget(row(dup, remove))
        lay.addLayout(left)
        self.shape_detail = QVBoxLayout()
        holder = QWidget()
        holder.setLayout(self.shape_detail)
        lay.addWidget(_scroll(holder), 1)
        self.shape_list.currentRowChanged.connect(self._show_shape)
        return w

    def _load_shapes(self, select: int = 0) -> None:
        self.shape_list.blockSignals(True)
        self.shape_list.clear()
        for o in self.data["objects"]:
            self.shape_list.addItem(QListWidgetItem(self._shape_title(o)))
        if self.data["objects"]:
            self.shape_list.setCurrentRow(min(select, len(self.data["objects"]) - 1))
        self.shape_list.blockSignals(False)
        self._show_shape(self.shape_list.currentRow())

    def _shape_title(self, o: dict[str, Any]) -> str:
        kind = KIND_TEXT.get(str(o.get("type")), str(o.get("type")))
        metal = " · metal" if o.get("name") in self.data["pec"] or o.get("material") == "pec" else ""
        return f"{o.get('name', '?')}\n{kind}{metal}"

    def _new_name(self, base: str) -> str:
        names = set(self.shape_names())
        n = 1
        while f"{base}{n}" in names:
            n += 1
        return f"{base}{n}"

    def _add_shape(self, kind: str) -> None:
        name = self._new_name(KIND_TEXT[kind])
        o: dict[str, Any] = {"name": name, "type": kind}
        if kind == "box":
            o.update(origin=[0, 0, 0], size=[10, 10, "h"], material="pec")
        elif kind == "cylinder":
            o.update(axis="Z", origin=[0, 0, 0], radius=1, height="h", material="pec")
        elif kind == "rectangle":
            o.update(plane="XY", origin=[0, 0, "h"], size=[10, 10])
        elif kind == "circle":
            o.update(plane="XY", origin=[0, 0, "h"], radius=5)
        else:
            o.update(points=[[0, 0, "h"], [10, 0, "h"], [10, 10, "h"], [0, 10, "h"]])
        self.data["objects"].append(o)
        self._load_shapes(len(self.data["objects"]) - 1)
        self._emit()

    def _duplicate_shape(self) -> None:
        i = self.shape_list.currentRow()
        if i < 0:
            return
        o = copy.deepcopy(self.data["objects"][i])
        o["name"] = self._new_name(str(o.get("name", "Shape")).rstrip("0123456789") or "Shape")
        if self.data["objects"][i].get("name") in self.data["pec"]:
            self.data["pec"].append(o["name"])
        self.data["objects"].insert(i + 1, o)
        self._load_shapes(i + 1)
        self._emit()

    def _remove_shape(self) -> None:
        i = self.shape_list.currentRow()
        if i < 0:
            return
        name = self.data["objects"].pop(i).get("name")
        self.data["pec"] = [n for n in self.data["pec"] if n != name]
        self._load_shapes(max(0, i - 1))
        self._emit()

    def _show_shape(self, i: int) -> None:
        if self._shape_box is not None:
            self.shape_detail.removeWidget(self._shape_box)
            _drop(self._shape_box)
            self._shape_box = None
        if i < 0 or i >= len(self.data["objects"]):
            self._shape_box = label(
                "Add a shape: a box for the board, a rectangle for the ground, an outline "
                "for a patch and a small sheet for the port.",
                "hint",
            )
            self.shape_detail.addWidget(self._shape_box)
            return
        self._shape_box = ShapeEditor(self, i)
        self.shape_detail.addWidget(self._shape_box)

    def shape_edited(self, i: int, old_name: str) -> None:
        o = self.data["objects"][i]
        new = o.get("name", "")
        if old_name and new != old_name:  # follow a rename everywhere the shape is named
            self.data["pec"] = [new if n == old_name else n for n in self.data["pec"]]
            for op in self.data["operations"]:
                for key in ("tools", "objects"):
                    if isinstance(op.get(key), list):
                        op[key] = [new if n == old_name else n for n in op[key]]
                if op.get("blank") == old_name:
                    op["blank"] = new
            for p in self.data["ports"]:
                if p.get("sheet") == old_name:
                    p["sheet"] = new
        item = self.shape_list.item(i)
        if item is not None:
            item.setText(self._shape_title(o))
        self._emit()

    # ------------------------------------------------------------------ cuts and joins
    def _operations(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(2, 4, 8, 4)
        lay.setSpacing(10)
        lay.addWidget(
            label(
                "Cut shapes out of another (a slot in a ground, a hole in a board) or join touching metal shapes "
                "into one. Most antennas need none.",
                "hint",
            )
        )
        self.ops_box = QVBoxLayout()
        self.ops_box.setSpacing(8)
        lay.addLayout(self.ops_box)
        add_cut = _ghost("+ Cut away")
        add_join = _ghost("+ Join")
        add_cut.clicked.connect(lambda: self._add_operation("subtract"))
        add_join.clicked.connect(lambda: self._add_operation("unite"))
        lay.addWidget(row(add_cut, add_join))
        lay.addStretch(1)
        return w

    def _load_operations(self) -> None:
        _clear(self.ops_box)
        for i, op in enumerate(self.data["operations"]):
            self.ops_box.addWidget(self._operation_row(i, op))
        pointer_cursors(self)

    def _operation_row(self, i: int, op: dict[str, Any]) -> QWidget:
        box = QFrame()
        box.setObjectName("card")
        lay = QHBoxLayout(box)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)
        cut = op.get("op") == "subtract"
        first = QComboBox()
        first.setEditable(True)
        first.addItems(self.shape_names())
        others = QLineEdit()
        others.setPlaceholderText("shape names, separated by commas")
        if cut:
            first.setCurrentText(str(op.get("blank", "")))
            others.setText(", ".join(op.get("tools", [])))
        else:
            objs = list(op.get("objects", []))
            first.setCurrentText(objs[0] if objs else "")
            others.setText(", ".join(objs[1:]))
        lay.addWidget(field("From" if cut else "Join", first), 1)
        lay.addWidget(field("cut away" if cut else "with", others), 2)
        remove = _ghost("Remove")
        lay.addWidget(remove, 0, Qt.AlignmentFlag.AlignBottom)

        def read() -> None:
            names = [n.strip() for n in others.text().split(",") if n.strip()]
            if cut:
                self.data["operations"][i] = {"op": "subtract", "blank": first.currentText().strip(), "tools": names}
            else:
                self.data["operations"][i] = {"op": "unite", "objects": [first.currentText().strip(), *names]}
            self._emit()

        def drop() -> None:
            self.data["operations"].pop(i)
            self._load_operations()
            self._emit()

        first.currentTextChanged.connect(lambda _: read())
        others.textEdited.connect(lambda _: read())
        remove.clicked.connect(drop)
        return box

    def _add_operation(self, kind: str) -> None:
        names = self.shape_names()
        if kind == "subtract":
            op: dict[str, Any] = {"op": "subtract", "blank": names[0] if names else "", "tools": []}
        else:
            op = {"op": "unite", "objects": names[:2]}
        self.data["operations"].append(op)
        self._load_operations()
        self._emit()

    # ------------------------------------------------------------------ ports
    def _ports(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(2, 4, 8, 4)
        lay.setSpacing(10)
        lay.addWidget(
            label(
                "Where the antenna is fed: one or two ports. A lumped port is a small sheet between the feed and "
                "its ground; its direction is the E field, from ground to feed. A wave port closes a waveguide.",
                "hint",
            )
        )
        self.ports_box = QVBoxLayout()
        self.ports_box.setSpacing(10)
        lay.addLayout(self.ports_box)
        self.add_port = _ghost("+ Add port")
        self.add_port.clicked.connect(self._new_port)
        lay.addWidget(row(self.add_port))
        lay.addStretch(1)
        return w

    def _load_ports(self) -> None:
        _clear(self.ports_box)
        for i, p in enumerate(self.data["ports"]):
            self.ports_box.addWidget(self._port_card(i, p))
        self.add_port.setEnabled(len(self.data["ports"]) < 2)
        pointer_cursors(self)

    def _new_port(self) -> None:
        sheets = self.sheet_names()
        guess = next((s for s in sheets if "port" in s.lower()), sheets[-1] if sheets else "")
        self.data["ports"].append({"type": "lumped", "sheet": guess, "axis": "ZPos"})
        self._load_ports()
        self._emit()

    def _port_card(self, i: int, p: dict[str, Any]) -> QWidget:
        box = QFrame()
        box.setObjectName("card")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)
        kind = QComboBox()
        kind.addItem("Lumped", "lumped")
        kind.addItem("Wave port", "wave")
        kind.setCurrentIndex(max(0, kind.findData(p.get("type", "lumped"))))
        sheet = QComboBox()
        sheet.setEditable(True)
        sheet.addItems(self.sheet_names())
        sheet.setCurrentText(str(p.get("sheet", "")))
        remove = _ghost("Remove")
        head = QHBoxLayout()
        head.addWidget(label(f"Port {i + 1}", "cardTitle", wrap=False))
        head.addStretch(1)
        head.addWidget(remove)
        lay.addLayout(head)
        fields = QHBoxLayout()
        fields.setSpacing(10)
        fields.addWidget(field("Type", kind), 1)
        fields.addWidget(field("Sheet", sheet), 2)
        lay.addLayout(fields)
        axis = QComboBox()
        for a in AXES:
            axis.addItem(AXIS_TEXT[a], a)
        axis.setCurrentIndex(max(0, axis.findData(p.get("axis", "ZPos"))))
        imp = _spin(1, 1000, float(p.get("impedance", 50.0)), " Ω", 1)
        line = p.get("line") or [[0, 0, 0], [0, 0, "h"]]
        ends = [[ValueEdit(v) for v in pt] for pt in line]
        lumped_row = row(field("E-field direction", axis), field("Impedance", imp))
        wave_row = QWidget()
        wl = QGridLayout(wave_row)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setHorizontalSpacing(8)
        for r, (title, pts) in enumerate((("Line from", ends[0]), ("to", ends[1]))):
            wl.addWidget(label(title, "fieldLabel", wrap=False), r, 0)
            for c, e in enumerate(pts):
                e.setPlaceholderText("xyz"[c])
                wl.addWidget(e, r, c + 1)
        lay.addWidget(lumped_row)
        lay.addWidget(wave_row)

        def read() -> None:
            t = kind.currentData()
            lumped_row.setVisible(t == "lumped")
            wave_row.setVisible(t == "wave")
            if t == "lumped":
                new: dict[str, Any] = {
                    "type": "lumped",
                    "sheet": sheet.currentText().strip(),
                    "axis": axis.currentData(),
                }
                if abs(imp.value() - 50) > 1e-9:
                    new["impedance"] = imp.value()
            else:
                new = {
                    "type": "wave",
                    "sheet": sheet.currentText().strip(),
                    "line": [[e.value() for e in pts] for pts in ends],
                }
            self.data["ports"][i] = new

        def edited() -> None:
            read()
            self._emit()

        def drop() -> None:
            self.data["ports"].pop(i)
            self._load_ports()
            self._emit()

        kind.currentIndexChanged.connect(lambda _: edited())
        sheet.currentTextChanged.connect(lambda _: edited())
        axis.currentIndexChanged.connect(lambda _: edited())
        imp.valueChanged.connect(lambda _: edited())
        for pts in ends:
            for e in pts:
                e.textEdited.connect(lambda _: edited())
        remove.clicked.connect(drop)
        lumped_row.setVisible(kind.currentData() == "lumped")
        wave_row.setVisible(kind.currentData() == "wave")
        return box


class ShapeEditor(QWidget):
    """The fields of one shape, edited in place in the form's specification."""

    def __init__(self, form: SpecForm, index: int) -> None:
        super().__init__()
        self.form, self.i = form, index
        o = form.data["objects"][index]
        self.o = o
        kind = o.get("type")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.setSpacing(12)
        self.name = QLineEdit(str(o.get("name", "")))
        self.name.setToolTip("Letters, digits and _, starting with a letter")
        lay.addWidget(
            row(field("Name", self.name), field("Kind", label(KIND_TEXT.get(str(kind), str(kind)), wrap=False)))
        )
        self.name.editingFinished.connect(self._rename)

        if kind in SOLIDS:
            self.material = QComboBox()
            self.material.setEditable(True)
            self.material.addItems(["pec", "air", *form.data["materials"].keys()])
            self.material.setCurrentText(str(o.get("material", "pec")))
            self.material.currentTextChanged.connect(lambda t: self._set("material", t.strip()))
            lay.addWidget(field("Material (pec is metal)", self.material))
        else:
            self.metal = QCheckBox("Metal (a conductor)")
            self.metal.setChecked(o.get("name") in form.data["pec"])
            self.metal.toggled.connect(self._metal)
            lay.addWidget(self.metal)
            self.plane: QComboBox | None = None
            if kind in ("rectangle", "circle"):
                self.plane = QComboBox()
                self.plane.addItems(["XY", "YZ", "ZX"])
                self.plane.setCurrentText(str(o.get("plane", "XY")))
                self.plane.currentTextChanged.connect(self._plane)
                lay.addWidget(field("Plane", self.plane))

        if kind == "box":
            lay.addWidget(self._triple("Corner (x, y, z)", "origin"))
            lay.addWidget(self._triple("Size (dx, dy, dz)", "size"))
        elif kind == "cylinder":
            axis = QComboBox()
            axis.addItems(["X", "Y", "Z"])
            axis.setCurrentText(str(o.get("axis", "Z")))
            axis.currentTextChanged.connect(lambda t: self._set("axis", t))
            lay.addWidget(field("Axis", axis))
            lay.addWidget(self._triple("Centre of the base (x, y, z)", "origin"))
            lay.addWidget(row(self._single("Radius", "radius"), self._single("Height", "height")))
        elif kind == "rectangle":
            lay.addWidget(self._triple("Corner (x, y, z)", "origin"))
            self.size_box = QWidget()
            self.size_lay = QVBoxLayout(self.size_box)
            self.size_lay.setContentsMargins(0, 0, 0, 0)
            lay.addWidget(self.size_box)
            self._size_fields()
        elif kind == "circle":
            lay.addWidget(self._triple("Centre (x, y, z)", "origin"))
            lay.addWidget(row(self._single("Radius", "radius")))
        elif kind == "polyline":
            lay.addWidget(label("Corners of the outline, in order.", "hint"))
            self.points = _edit_table(["x", "y", "z"])
            self.points.setMinimumHeight(220)
            self._fill_points()
            self.points.itemChanged.connect(lambda _: self._read_points())
            lay.addWidget(self.points)
            add = _ghost("+ Add corner")
            remove = _ghost("Remove corner")
            add.clicked.connect(self._add_point)
            remove.clicked.connect(self._remove_point)
            lay.addWidget(row(add, remove))

        rep = o.get("repeat") if isinstance(o.get("repeat"), dict) else None
        self.repeat = QCheckBox("Repeat this shape (an array of copies)")
        self.repeat.setChecked(rep is not None)
        self.count = QSpinBox()
        self.count.setRange(2, 64)
        self.count.setValue(int(rep.get("count", 2)) if rep else 2)
        offset = rep.get("offset", [10, 0, 0]) if rep else [10, 0, 0]
        self.offset = [ValueEdit(v, "xyz"[k]) for k, v in enumerate(offset)]
        self.rep_box = row(
            field("Copies", self.count), *[field(f"Step {'xyz'[k]}", e) for k, e in enumerate(self.offset)]
        )
        lay.addWidget(self.repeat)
        lay.addWidget(self.rep_box)
        self.rep_box.setVisible(self.repeat.isChecked())
        self.repeat.toggled.connect(self._read_repeat)
        self.count.valueChanged.connect(lambda _: self._read_repeat())
        for e in self.offset:
            e.textEdited.connect(lambda _: self._read_repeat())
        lay.addStretch(1)
        pointer_cursors(self)

    # ------------------------------------------------------------------ fields
    def _set(self, key: str, value: Any) -> None:
        self.o[key] = value
        self.form.shape_edited(self.i, str(self.o.get("name", "")))

    def _triple(self, title: str, key: str) -> QWidget:
        vals = list(self.o.get(key) or [0, 0, 0])
        edits = [ValueEdit(v, "xyz"[k]) for k, v in enumerate(vals[:3])]

        def read() -> None:
            self._set(key, [e.value() for e in edits])

        for e in edits:
            e.textEdited.connect(lambda _: read())
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addWidget(label(title, "fieldLabel", wrap=False))
        lay.addWidget(row(*edits, stretch_last=True))
        return box

    def _single(self, title: str, key: str) -> QWidget:
        e = ValueEdit(self.o.get(key, ""))
        e.textEdited.connect(lambda _: self._set(key, e.value()))
        return field(title, e)

    def _size_fields(self) -> None:
        _clear(self.size_lay)
        a, b = PLANE_SIZE.get(str(self.o.get("plane", "XY")), ("dx", "dy"))
        vals = list(self.o.get("size") or [10, 10])
        edits = [ValueEdit(v, n) for v, n in zip(vals[:2], (a, b), strict=False)]

        def read() -> None:
            self._set("size", [e.value() for e in edits])

        for e in edits:
            e.textEdited.connect(lambda _: read())
        self.size_lay.addWidget(label(f"Size ({a}, {b})", "fieldLabel", wrap=False))
        self.size_lay.addWidget(row(*edits, stretch_last=True))

    def _plane(self, plane: str) -> None:
        self._set("plane", plane)
        if self.o.get("type") == "rectangle":
            self._size_fields()

    def _metal(self, on: bool) -> None:
        name = self.o.get("name")
        pec = [n for n in self.form.data["pec"] if n != name]
        if on:
            pec.append(name)
        self.form.data["pec"] = pec
        self.form.shape_edited(self.i, str(name))

    def _rename(self) -> None:
        old = str(self.o.get("name", ""))
        new = self.name.text().strip()
        if new and new != old:
            self.o["name"] = new
            self.form.shape_edited(self.i, old)

    def _read_repeat(self) -> None:
        self.rep_box.setVisible(self.repeat.isChecked())
        if self.repeat.isChecked():
            self.o["repeat"] = {"count": self.count.value(), "offset": [e.value() for e in self.offset]}
        else:
            self.o.pop("repeat", None)
        self.form.shape_edited(self.i, str(self.o.get("name", "")))

    # ------------------------------------------------------------------ outline corners
    def _fill_points(self) -> None:
        self.points.blockSignals(True)
        pts = self.o.get("points") or []
        self.points.setRowCount(len(pts))
        for r, p in enumerate(pts):
            for c in range(3):
                self.points.setItem(r, c, QTableWidgetItem(show_value(p[c] if c < len(p) else 0)))
        self.points.blockSignals(False)

    def _read_points(self) -> None:
        pts = []
        for r in range(self.points.rowCount()):
            pts.append([parse_value(_cell(self.points, r, c) or "0") for c in range(3)])
        self._set("points", pts)

    def _add_point(self) -> None:
        r = self.points.currentRow()
        r = self.points.rowCount() if r < 0 else r + 1
        last = self.o.get("points", [[0, 0, 0]])
        z = last[-1][2] if last and len(last[-1]) > 2 else 0
        self.points.blockSignals(True)
        self.points.insertRow(r)
        for c, v in enumerate((0, 0, z)):
            self.points.setItem(r, c, QTableWidgetItem(show_value(v)))
        self.points.blockSignals(False)
        self.points.setCurrentCell(r, 0)
        self._read_points()

    def _remove_point(self) -> None:
        r = self.points.currentRow()
        if r >= 0:
            self.points.removeRow(r)
            self._read_points()


__all__ = ["BLANK", "SpecForm", "dump_spec", "parse_value", "show_value"]
