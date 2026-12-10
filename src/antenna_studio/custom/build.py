"""A specification turned into a solver-neutral :class:`Model` and the tuner for it.

``load`` returns every problem it finds at once (``SpecError``), each naming where it is, so a
specification can be fixed in one pass.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from antenna_studio.constants import C_MM_GHZ
from antenna_studio.core import expr as ex
from antenna_studio.core.errors import DesignInputError
from antenna_studio.core.geometry import (
    AEDT_RESERVED,
    PEC,
    VACUUM,
    Box,
    Circle,
    Cut,
    Cylinder,
    LumpedPort,
    Material,
    Model,
    Polygon,
    Port,
    Shape,
    SolvePlan,
    Variable,
    WavePort,
)
from antenna_studio.custom.spec import (
    AntennaSpec,
    BoxSpec,
    CircleSpec,
    CylinderSpec,
    LumpedPortSpec,
    PolylineSpec,
    RectangleSpec,
    SubtractSpec,
    UniteSpec,
)
from antenna_studio.custom.units import LENGTH, PLAIN, UNIT_VAR, to_model
from antenna_studio.tuning.project import ProjectTuner, TunedVar

_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


class SpecError(DesignInputError):
    """Everything wrong with a specification, one line each."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = list(problems)
        super().__init__("the specification has problems:\n" + "\n".join(f"  - {p}" for p in self.problems))


@dataclass
class CustomDesign:
    spec: AntennaSpec
    model: Model
    warnings: list[str] = field(default_factory=list)

    @property
    def tuned(self) -> list[str]:
        return [k for k, v in self.spec.variables.items() if v.tune]

    def tuner(self) -> ProjectTuner:
        s = self.spec
        variables = tuple(
            TunedVar(k, float(v.min or 0), float(v.max or 0), v.freq_scaling) for k, v in s.variables.items() if v.tune
        )
        if not variables:
            raise DesignInputError(f"{s.name}: no variable is marked 'tune', so there is nothing to tune")
        return CustomTuner(
            f0_ghz=s.f0,
            variables=variables,
            band=s.band,
            target_db=s.targets.s11_db,
            max_iter=s.max_solves,
            gain_dbi=s.targets.gain_dbi,
        )


@dataclass
class CustomTuner(ProjectTuner):
    """:class:`ProjectTuner` plus the optional minimum peak gain of a specification."""

    gain_dbi: float | None = None

    def run(self, solver: Any, start: Mapping[str, float]) -> Any:
        res = super().run(solver, start)
        if self.gain_dbi is not None:
            read = getattr(solver, "peak_gain_db", None)
            g = read() if read else None
            if g is not None:
                res.measured["peak_gain_dbi"] = g
            ok = g is not None and g >= self.gain_dbi
            res.success = res.success and ok
            res.message += f"; peak gain {'unreadable' if g is None else f'{g:.2f} dBi'} (target ≥ {self.gain_dbi:g})"
        return res

    def checks(self, result: Any) -> list[Any]:
        from antenna_studio.tuning.checks import at_least

        out = super().checks(result)
        if self.gain_dbi is not None:
            out.append(at_least("Peak gain", result.measured.get("peak_gain_dbi"), self.gain_dbi, "dBi"))
        return out


# ------------------------------------------------------------------ loading
def _validation_problems(e: ValidationError) -> list[str]:
    out = []
    for err in e.errors():
        where = ".".join(str(p) for p in err["loc"] if not str(p).endswith("Spec"))
        msg = err["msg"].removeprefix("Value error, ")
        out.append(f"{where}: {msg}" if where else msg)
    return out


def read_spec(source: str | Path | Mapping[str, Any]) -> AntennaSpec:
    """Parse a specification file (or its data) without building it."""
    if isinstance(source, Mapping):
        data: Any = dict(source)
    else:
        path = Path(source)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError as e:
            raise DesignInputError(f"could not read {path}: {e}") from None
        except json.JSONDecodeError as e:
            raise SpecError([f"{path.name} is not valid JSON: {e.msg} (line {e.lineno}, column {e.colno})"]) from None
    try:
        return AntennaSpec.model_validate(data)
    except ValidationError as e:
        raise SpecError(_validation_problems(e)) from None


def load(source: str | Path | Mapping[str, Any]) -> CustomDesign:
    """A specification checked and turned into a model. Raises :class:`SpecError` listing every problem."""
    spec = read_spec(source)
    return _Builder(spec).build()


class _Builder:
    def __init__(self, spec: AntennaSpec) -> None:
        self.spec = spec
        self.problems: list[str] = []
        self.warnings: list[str] = []
        self.dims: dict[str, int] = {}
        self.values: dict[str, float] = {}
        self.uses_unit = False

    def problem(self, where: str, why: object) -> None:
        self.problems.append(f"{where}: {why}")

    def expr(self, where: str, value: str | float, want: int = LENGTH) -> ex.Expr:
        try:
            e, used = to_model(value, self.dims, want)
        except DesignInputError as err:
            self.problem(where, err)
            return 0.0
        self.uses_unit |= used
        return e

    # ---------------------------------------------------------------- variables
    def variables(self) -> list[Variable]:
        s = self.spec
        self.dims[UNIT_VAR] = LENGTH
        self.values[UNIT_VAR] = 1.0
        out: list[Variable] = []
        pending = dict(s.variables)
        for name in pending:
            if not _NAME.match(name) or name.lower() in AEDT_RESERVED or name == UNIT_VAR:
                self.problem(f"variables.{name}", "name not allowed (letters, digits, underscore; not an HFSS name)")
        while pending:
            progressed = False
            for name, v in list(pending.items()):
                refs = ex.names(v.value) if isinstance(v.value, str) else set()
                if refs - set(self.dims) - set(ex.CONSTANTS) and refs & set(pending):
                    continue  # wait for the variables it uses
                want = LENGTH if v.unit == "mm" else PLAIN
                pending.pop(name)
                progressed = True
                e = self.expr(f"variables.{name}", v.value, want)
                if isinstance(e, str):
                    try:
                        val = ex.evaluate(e, self.values)
                    except DesignInputError as err:
                        self.problem(f"variables.{name}", err)
                        continue
                    out.append(Variable(name, val, v.unit, v.description, expr=e))
                else:
                    val = float(e)
                    out.append(Variable(name, val, v.unit, v.description))
                self.dims[name] = want
                self.values[name] = val
                if v.unit == "mm" and not v.tune and val <= 0 and not isinstance(v.value, str):
                    self.warnings.append(f"variables.{name} is {val:g} mm; lengths are usually positive")
            if not progressed:
                for name in pending:
                    self.problem(f"variables.{name}", "refers to an unknown variable or to itself (a cycle)")
                break
        return out

    # ---------------------------------------------------------------- objects
    def _shifted(self, pt: Sequence[str | float], offset: Sequence[str | float] | None, k: int) -> list[str | float]:
        if not offset or k == 0:
            return list(pt)
        return [f"({p}) + {k}*({o})" for p, o in zip(pt, offset, strict=True)]

    def _point(self, where: str, pt: Sequence[str | float]) -> tuple[ex.Expr, ex.Expr, ex.Expr]:
        x, y, z = (self.expr(where, c) for c in pt)
        return (x, y, z)

    def shapes(self) -> list[Shape]:
        s = self.spec
        pec = set(s.pec)
        out: list[Shape] = []
        names: set[str] = set()
        mats = set(s.materials) | {"pec", "air", "vacuum"}
        for obj in s.objects:
            count = obj.repeat.count if obj.repeat else 1
            offset = list(obj.repeat.offset) if obj.repeat else None
            for k in range(count):
                name = f"{obj.name}{k + 1}" if obj.repeat else obj.name
                where = f"objects.{name}"
                if name in names:
                    self.problem(where, "duplicate name")
                    continue
                names.add(name)
                conductor = obj.name in pec or name in pec
                if isinstance(obj, BoxSpec | CylinderSpec) and obj.material not in mats:
                    self.problem(where, f"material {obj.material!r} is not defined in 'materials'")
                    continue
                if isinstance(obj, BoxSpec):
                    o = self._point(where, self._shifted(obj.origin, offset, k))
                    out.append(Box(name, o, self._point(where, obj.size), _material(obj.material)))
                elif isinstance(obj, CylinderSpec):
                    o = self._point(where, self._shifted(obj.origin, offset, k))
                    r, h = self.expr(where, obj.radius), self.expr(where, obj.height)
                    out.append(Cylinder(name, obj.axis, o, r, h, _material(obj.material)))
                elif isinstance(obj, CircleSpec):
                    c = self._point(where, self._shifted(obj.origin, offset, k))
                    plane = "XZ" if obj.plane == "ZX" else obj.plane
                    out.append(Circle(name, plane, c, self.expr(where, obj.radius), conductor=conductor))
                elif isinstance(obj, RectangleSpec):
                    corner = self._shifted(obj.origin, offset, k)
                    out.append(Polygon(name, self._rect_corners(where, obj, corner), conductor=conductor))
                elif isinstance(obj, PolylineSpec):
                    pts = tuple(self._point(where, self._shifted(p, offset, k)) for p in obj.points)
                    out.append(Polygon(name, pts, conductor=conductor))
        unknown = [n for n in pec if n not in names and not any(m.startswith(n) for m in names)]
        for n in unknown:
            self.problem("pec", f"{n!r} is not an object")
        solids = {sh.name for sh in out if isinstance(sh, Box | Cylinder)}
        for n in pec & solids:
            self.problem("pec", f'{n!r} is a solid: give it the material "pec" instead')
        return out

    def _rect_corners(
        self, where: str, obj: RectangleSpec, origin: Sequence[str | float]
    ) -> tuple[tuple[ex.Expr, ex.Expr, ex.Expr], ...]:
        """Rectangles become four-corner polygons: no ambiguity about each plane's size order."""
        i, j = {"XY": (0, 1), "YZ": (1, 2), "ZX": (2, 0)}[obj.plane]
        a, b = obj.size
        corners = []
        for da, db in ((None, None), (a, None), (a, b), (None, b)):
            pt: list[str | float] = list(origin)
            if da is not None:
                pt[i] = f"({pt[i]}) + ({da})"
            if db is not None:
                pt[j] = f"({pt[j]}) + ({db})"
            corners.append(self._point(where, pt))
        return tuple(corners)

    # ---------------------------------------------------------------- operations, ports, plan
    def operations(self, shapes: list[Shape]) -> tuple[list[Cut], list[tuple[str, ...]]]:
        names = {sh.name for sh in shapes}
        cuts, merges = [], []
        for i, op in enumerate(self.spec.operations):
            if isinstance(op, SubtractSpec):
                missing = [n for n in (op.blank, *op.tools) if n not in names]
                if missing:
                    self.problem(f"operations[{i}]", f"unknown object(s) {missing}")
                    continue
                cuts.append(Cut(op.blank, tuple(op.tools)))
            elif isinstance(op, UniteSpec):
                missing = [n for n in op.objects if n not in names]
                if missing:
                    self.problem(f"operations[{i}]", f"unknown object(s) {missing}")
                    continue
                merges.append(tuple(op.objects))
        return cuts, merges

    def ports(self, shapes: list[Shape]) -> list[Port]:
        by_name = {sh.name: sh for sh in shapes}
        out: list[Port] = []
        for i, p in enumerate(self.spec.ports, 1):
            where = f"ports[{i - 1}]"
            sheet = by_name.get(p.sheet)
            if not isinstance(sheet, Polygon | Circle):
                self.problem(where, f"sheet {p.sheet!r} must be a rectangle, circle or polyline object")
                continue
            if p.sheet in self.spec.pec:
                self.problem(where, f"port sheet {p.sheet!r} must not be listed in 'pec'")
                continue
            if isinstance(p, LumpedPortSpec):
                line = self._lumped_line(where, sheet, p.axis)
                if line is not None:
                    out.append(LumpedPort(f"P{i}", p.sheet, line[0], line[1], p.impedance))
            else:
                a = tuple(self.expr(where, c) for c in p.line[0])
                b = tuple(self.expr(where, c) for c in p.line[1])
                out.append(WavePort(f"P{i}", p.sheet, (a[0], a[1], a[2]), (b[0], b[1], b[2])))
        return out

    def _lumped_line(
        self, where: str, sheet: Polygon | Circle, axis: str
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
        """The integration line across the port sheet along ``axis``, at the start values (HFSS fixes it)."""
        probe = Model("probe", tuple(Variable(k, v) for k, v in self.values.items()), (sheet,), (),
                      SolvePlan(1, 1, 2, 2))  # fmt: skip
        try:
            pts = probe.points(sheet)
        except DesignInputError as e:
            self.problem(where, e)
            return None
        k = "XYZ".index(axis[0])
        lo = [min(p[d] for p in pts) for d in range(3)]
        hi = [max(p[d] for p in pts) for d in range(3)]
        if hi[k] - lo[k] < 1e-9:
            self.problem(where, f"the sheet has no extent along {axis[0]}, so the port's E field cannot run along it")
            return None
        mid = [(lo[d] + hi[d]) / 2 for d in range(3)]
        start, end = list(mid), list(mid)
        start[k], end[k] = (lo[k], hi[k]) if axis.endswith("Pos") else (hi[k], lo[k])
        return (start[0], start[1], start[2]), (end[0], end[1], end[2])

    def plan(self) -> SolvePlan:
        """Sweep and mesh frequencies, after the original script: margin round the band, finer steps
        for narrow bands, an interpolating sweep for wide ones, the mesh at the band's top."""
        s = self.spec
        f0 = s.f0
        lo, hi = s.band if s.band else (0.99 * f0, 1.01 * f0)
        span = hi - lo
        margin = max(0.25 * f0, 0.5 * span)
        start, stop = max(0.05, lo - margin), hi + margin
        step = min(f0 / 100.0, span / 6.0)
        points = int(min(401, max(81, round((stop - start) / step) + 1)))
        wide = hi / lo > 1.3
        return SolvePlan(
            f_adapt_ghz=hi if wide else f0,
            sweep_start_ghz=start,
            sweep_stop_ghz=stop,
            sweep_points=points,
            sweep_type="Interpolating" if wide or (stop - start) / f0 > 0.8 else "Fast",
            pad_mm=s.radiation_pad_mm,
        )

    def tuned_ports(self, model: Model) -> None:
        """A tuned variable, or one derived from it, must not move a port sheet (HFSS fixes the port line)."""
        tuned = {k for k, v in self.spec.variables.items() if v.tune}
        roots: dict[str, set[str]] = {k: {k} for k in tuned}  # the tuned variables each name moves with
        for v in model.variables:  # derived variables follow the ones they use
            if v.expr is not None:
                behind = set().union(*(roots.get(n, set()) for n in ex.names(v.expr)))
                if behind:
                    roots[v.name] = behind
        for p in model.ports:
            sheet = model.shape(p.sheet)
            exprs = [e for _, e in Model("s", (), (sheet,), (), model.plan).expressions()]  # the sheet's own
            used = {n for e in exprs for n in ex.names(e)} & set(roots)
            moved = sorted(set().union(*(roots[n] for n in used))) if used else []
            if moved:
                via = sorted(used - set(moved))
                through = f" (through {', '.join(via)})" if via else ""
                self.problem(
                    f"ports ({p.sheet})",
                    f"the port sheet moves with tuned variable(s) {moved}{through}; HFSS fixes a port when it "
                    "is created. Anchor the geometry at the feed, or do not tune those variables.",
                )

    def build(self) -> CustomDesign:
        s = self.spec
        for k in s.materials:
            if not _NAME.match(k) or k in ("pec", "air", "vacuum"):
                self.problem(f"materials.{k}", "name not allowed")
        variables = self.variables()
        shapes = self.shapes()
        cuts, merges = self.operations(shapes)
        ports = self.ports(shapes)
        if self.problems:
            raise SpecError(self.problems)
        if self.uses_unit:
            variables.insert(0, Variable(UNIT_VAR, 1.0, "mm", "one millimetre (plain numbers added to lengths)"))
        if not s.pec and not any(isinstance(sh, Box | Cylinder) and sh.material == PEC for sh in shapes):
            self.problem("pec", "no conductor: list sheet names in 'pec' or give a solid the material \"pec\"")
        tools = {t for c in cuts for t in c.tools}
        port_sheets = {p.sheet for p in s.ports}
        stray = [
            sh.name
            for sh in shapes
            if isinstance(sh, Polygon | Circle) and not sh.conductor and sh.name not in tools | port_sheets
        ]
        if stray:
            self.warnings.append(
                "sheets that are neither conductors nor ports (HFSS ignores them): " + ", ".join(stray)
            )
        mats = tuple(Material(k, m.er, m.tand) for k, m in s.materials.items())
        slug = re.sub(r"\W+", "_", s.name).strip("_").lower()[:40] or "custom"
        model = Model(
            name=slug,
            variables=tuple(variables),
            shapes=tuple(shapes),
            ports=tuple(ports),
            plan=self.plan(),
            materials=mats,
            notes=tuple(self.warnings),
            merge=tuple(merges),
            cuts=tuple(cuts),
        )
        try:
            model.validate()
        except DesignInputError as e:
            self.problems.append(str(e).removeprefix(f"{slug}: "))
        self.tuned_ports(model)
        if self.problems:
            raise SpecError(self.problems)
        lo, hi = model.bounds()
        size = max(hi[d] - lo[d] for d in range(3))
        lam = C_MM_GHZ / s.f0
        if size > 6 * lam:
            self.warnings.append(
                f"the model is {size:.0f} mm ({size / lam:.1f} wavelengths) long; the solve will be slow"
            )
        if size < lam / 40:
            self.warnings.append(
                f"the model is only {size:.2f} mm ({size / lam:.3f} wavelengths); check the units (mm)"
            )
        if not any(v.tune for v in s.variables.values()):
            self.warnings.append("no variable is marked 'tune': the antenna can be built and solved, not tuned")
        return CustomDesign(s, replace(model, notes=tuple(self.warnings)), self.warnings)


def _material(name: str) -> str:
    return VACUUM if name in ("air", "vacuum") else (PEC if name == "pec" else name)
