"""Solver-neutral description of an antenna model.

An antenna turns its synthesis result into a :class:`Model`: named variables, solids and sheets
whose coordinates are expressions over those variables, ports, and a solve plan. A solver
backend (HFSS today) draws the model; tuners change variables by name and re-solve. Because a
model is plain data it can be validated, previewed and unit-tested without any solver.

Lengths are in millimetres, frequencies in GHz.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from typing import Literal

from antenna_studio.core import expr as ex
from antenna_studio.core.errors import DesignInputError

Expr = ex.Expr
Point = tuple[Expr, Expr, Expr]
Axis = Literal["X", "Y", "Z"]
Plane = Literal["XY", "YZ", "XZ"]
SweepType = Literal["Fast", "Interpolating", "Discrete"]

PEC = "pec"
VACUUM = "vacuum"
BUILTIN_MATERIALS = frozenset({PEC, VACUUM})


# Names HFSS predefines (constants and functions): a design variable with one of these names
# is refused at creation time, and every expression that uses it then fails.
AEDT_RESERVED = frozenset(
    {"pi", "e", "c0", "e0", "u0", "z0", "g0", "boltz", "x", "y", "z", "r", "phi", "theta", "rho", "freq", "time"}
)


@dataclass(frozen=True)
class Variable:
    name: str
    value: float
    unit: str = "mm"  # "" for dimensionless
    description: str = ""
    # A derived variable is an expression of earlier variables. It is created as that expression in
    # HFSS, so it follows when a variable it depends on is tuned; ``value`` is its value at the start.
    expr: str | None = None


@dataclass(frozen=True)
class Material:
    """A lossy dielectric. ``pec`` and ``vacuum`` are built in and need no entry.

    With ``dispersive_at_ghz`` set, ``er`` and ``tand`` are the values at that frequency and follow
    frequency from there (Djordjevic-Sarkar model); otherwise they are the same at every frequency.
    """

    name: str
    er: float
    tand: float = 0.0
    dispersive_at_ghz: float | None = None


@dataclass(frozen=True)
class Conductor:
    """A metal of finite conductivity, used for every conductor of a model instead of a perfect one:
    PEC solids and wires take it as their material, conductor sheets as a surface impedance."""

    name: str  # as the user chose it: copper, gold, ... or a conductivity
    conductivity: float  # S/m


# ------------------------------------------------------------------ shapes
@dataclass(frozen=True)
class Box:
    name: str
    origin: Point
    size: Point
    material: str


@dataclass(frozen=True)
class Cylinder:
    name: str
    axis: Axis
    origin: Point  # centre of the base
    radius: Expr
    height: Expr  # signed: negative grows along -axis
    material: str
    segments: int = 0  # 0 = true curved surface; N >= 3 = N-sided prism


@dataclass(frozen=True)
class Polygon:
    """A closed, flat, covered sheet through ``points``, with ``holes`` (closed outlines) cut out.

    ``conductor`` makes it a perfect electric sheet.
    """

    name: str
    points: tuple[Point, ...]
    conductor: bool = True
    holes: tuple[tuple[Point, ...], ...] = ()


@dataclass(frozen=True)
class Rectangle:
    """An axis-aligned sheet: ``origin`` is a corner, ``size`` the two extents in the plane's axes."""

    name: str
    plane: Plane
    origin: Point
    size: tuple[Expr, Expr]
    conductor: bool = True


@dataclass(frozen=True)
class Circle:
    """A flat disc centred on ``center`` in ``plane``; ``conductor`` makes it a perfect electric sheet."""

    name: str
    plane: Plane
    center: Point
    radius: Expr
    conductor: bool = True


@dataclass(frozen=True)
class WirePath:
    """A round perfect-conductor wire of ``radius`` along the polyline ``points`` (a helix, say)."""

    name: str
    points: tuple[Point, ...]
    radius: Expr
    segments: int = 8  # sides of the wire's cross-section


Shape = Box | Cylinder | Polygon | Rectangle | Circle | WirePath
Sheet = Polygon | Rectangle | Circle


@dataclass(frozen=True)
class LumpedPort:
    """A lumped port on sheet ``sheet``; the E-field integration line runs ``start`` -> ``end``."""

    name: str
    sheet: str
    start: Point
    end: Point
    impedance_ohm: float = 50.0


@dataclass(frozen=True)
class WavePort:
    """A one-mode wave port on sheet ``sheet`` (a waveguide cross-section); the integration line
    runs ``start`` -> ``end`` along the mode's E field. S11 is referenced to the mode's own
    impedance (no renormalisation to 50 ohm). The sheet must have solve-inside objects on one
    side only: close the guide behind it with a PEC box."""

    name: str
    sheet: str
    start: Point
    end: Point


Port = LumpedPort | WavePort


@dataclass(frozen=True)
class Cut:
    """``tools`` are subtracted from ``blank`` and disappear: sheets from a sheet, solids from a solid."""

    blank: str
    tools: tuple[str, ...]


@dataclass(frozen=True)
class LumpedRLC:
    """A lumped R || C element on sheet ``sheet`` (a switch, say); the current runs ``start`` -> ``end``.

    ``resistance`` and ``capacitance`` name model variables (units ohm and pF), so a tuner can switch
    the element between states by changing them."""

    name: str
    sheet: str
    start: Point
    end: Point
    resistance: str
    capacitance: str


@dataclass(frozen=True)
class SolvePlan:
    """Adaptive mesh frequency, frequency sweep and open-region size."""

    f_adapt_ghz: float
    sweep_start_ghz: float
    sweep_stop_ghz: float
    sweep_points: int
    sweep_type: SweepType = "Fast"
    max_passes: int = 10
    max_delta_s: float = 0.02
    pad_mm: float | None = None  # air around the model; None = a quarter wavelength at sweep start
    far_field: bool = True
    sweep_fields: bool = False  # keep fields at every sweep point (far field over frequency)

    def __post_init__(self) -> None:
        if not 0 < self.sweep_start_ghz < self.sweep_stop_ghz:
            raise DesignInputError("sweep start must be positive and below sweep stop")
        if self.sweep_points < 2:
            raise DesignInputError("a sweep needs at least 2 points")

    @property
    def pad(self) -> float:
        """Air padding in mm. A quarter wavelength at the lowest swept frequency by default."""
        return self.pad_mm if self.pad_mm is not None else 299.792458 / self.sweep_start_ghz / 4


@dataclass(frozen=True)
class Model:
    name: str
    variables: tuple[Variable, ...]
    shapes: tuple[Shape, ...]
    ports: tuple[Port, ...]
    plan: SolvePlan
    materials: tuple[Material, ...] = ()
    notes: tuple[str, ...] = field(default=())
    # groups of touching conductor sheets united into one (named after the group's first sheet),
    # so a feed network is one clean conductor rather than overlapping pieces
    merge: tuple[tuple[str, ...], ...] = ()  # conductor sheets, or PEC solids, united into one object
    rlcs: tuple[LumpedRLC, ...] = ()
    cuts: tuple[Cut, ...] = ()  # subtractions, applied after drawing and before merging
    conductor: Conductor | None = None  # None: conductors are perfect (lossless)

    # ---------------------------------------------------------- variables
    def values(self, **overrides: float) -> dict[str, float]:
        """Variable values in model units, with ``overrides`` applied (derived variables follow)."""
        out = {v.name: v.value for v in self.variables}
        unknown = set(overrides) - set(out)
        if unknown:
            raise DesignInputError(f"{self.name}: no variable(s) {', '.join(sorted(unknown))}")
        derived = [v for v in self.variables if v.expr is not None]
        fixed = sorted(n for n in overrides if any(v.name == n for v in derived))
        if fixed:
            raise DesignInputError(f"{self.name}: {', '.join(fixed)} derived from other variables; set those instead")
        out.update(overrides)
        for v in derived:  # in order: a derived variable may use the ones before it
            out[v.name] = ex.evaluate(v.expr or "", out)
        return out

    def variable(self, name: str) -> Variable:
        for v in self.variables:
            if v.name == name:
                return v
        raise DesignInputError(f"{self.name}: no variable {name!r}")

    def with_values(self, **overrides: float) -> Model:
        vals = self.values(**{k: v for k, v in overrides.items() if self.variable(k).expr is None})
        return replace(self, variables=tuple(replace(v, value=vals[v.name]) for v in self.variables))

    def shape(self, name: str) -> Shape:
        for s in self.shapes:
            if s.name == name:
                return s
        raise DesignInputError(f"{self.name}: no shape {name!r}")

    # ---------------------------------------------------------- geometry
    def points(self, shape: Shape, values: Mapping[str, float] | None = None) -> list[tuple[float, float, float]]:
        """Corner points of ``shape`` evaluated with ``values`` (bounding points for solids)."""
        vals = self.values() if values is None else values

        def p(pt: Point) -> tuple[float, float, float]:
            return (ex.evaluate(pt[0], vals), ex.evaluate(pt[1], vals), ex.evaluate(pt[2], vals))

        if isinstance(shape, Polygon):
            return [p(pt) for pt in shape.points]
        if isinstance(shape, WirePath):
            r = ex.evaluate(shape.radius, vals)
            pts = [p(pt) for pt in shape.points]
            return [(x - r, y - r, z - r) for x, y, z in pts] + [(x + r, y + r, z + r) for x, y, z in pts]
        if isinstance(shape, Box):
            o, s = p(shape.origin), p(shape.size)
            return [o, (o[0] + s[0], o[1] + s[1], o[2] + s[2])]
        if isinstance(shape, Rectangle):
            o = p(shape.origin)
            a, b = ex.evaluate(shape.size[0], vals), ex.evaluate(shape.size[1], vals)
            i, j = {"XY": (0, 1), "YZ": (1, 2), "XZ": (0, 2)}[shape.plane]
            far = list(o)
            far[i] += a
            far[j] += b
            return [o, (far[0], far[1], far[2])]
        if isinstance(shape, Circle):
            c = p(shape.center)
            r = ex.evaluate(shape.radius, vals)
            i, j = {"XY": (0, 1), "YZ": (1, 2), "XZ": (0, 2)}[shape.plane]
            lo_c, hi_c = list(c), list(c)
            for k in (i, j):
                lo_c[k] -= r
                hi_c[k] += r
            return [(lo_c[0], lo_c[1], lo_c[2]), (hi_c[0], hi_c[1], hi_c[2])]
        o = p(shape.origin)
        r, h = ex.evaluate(shape.radius, vals), ex.evaluate(shape.height, vals)
        k = "XYZ".index(shape.axis)
        lo, hi = list(o), list(o)
        for d in range(3):
            if d != k:
                lo[d] -= r
                hi[d] += r
        hi[k] += h
        return [(lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2])]

    def bounds(self, **overrides: float) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        """Axis-aligned bounding box of all shapes (mm)."""
        vals = self.values(**overrides)
        pts = [pt for s in self.shapes for pt in self.points(s, vals)]
        lo = tuple(min(pt[i] for pt in pts) for i in range(3))
        hi = tuple(max(pt[i] for pt in pts) for i in range(3))
        return (lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2])

    # ---------------------------------------------------------- checks
    def expressions(self) -> Iterator[tuple[str, Expr]]:
        for s in self.shapes:
            if isinstance(s, Polygon):
                for pt in (p for outline in (s.points, *s.holes) for p in outline):
                    yield from ((s.name, e) for e in pt)
            elif isinstance(s, WirePath):
                for pt in s.points:
                    yield from ((s.name, e) for e in pt)
                yield (s.name, s.radius)
            elif isinstance(s, Rectangle | Box):
                yield from ((s.name, e) for e in (*s.origin, *s.size))
            elif isinstance(s, Circle):
                yield from ((s.name, e) for e in (*s.center, s.radius))
            else:
                yield from ((s.name, e) for e in (*s.origin, s.radius, s.height))
        for p in self.ports:
            yield from ((p.name, e) for e in (*p.start, *p.end))
        for r in self.rlcs:
            yield from ((r.name, e) for e in (*r.start, *r.end, r.resistance, r.capacitance))
        for v in self.variables:
            if v.expr is not None:
                yield (v.name, v.expr)

    def validate(self) -> None:
        """Raise DesignInputError if names clash, references dangle, or a dimension is not positive."""
        names = [v.name for v in self.variables]
        dupes = {n for n in names if names.count(n) > 1}
        if dupes:
            raise DesignInputError(f"{self.name}: duplicate variable(s) {sorted(dupes)}")
        taken = sorted(n for n in names if n.lower() in AEDT_RESERVED)
        if taken:
            raise DesignInputError(f"{self.name}: variable name(s) {taken} are predefined in HFSS")
        shape_names = [s.name for s in self.shapes]
        if len(set(shape_names)) != len(shape_names):
            raise DesignInputError(f"{self.name}: duplicate shape names")
        if not self.ports:
            raise DesignInputError(f"{self.name}: a model needs at least one port")
        mats = {m.name for m in self.materials} | BUILTIN_MATERIALS
        for s in self.shapes:
            if isinstance(s, Box | Cylinder) and s.material not in mats:
                raise DesignInputError(f"{self.name}: shape {s.name!r} uses undefined material {s.material!r}")
        sheets = {s.name for s in self.shapes if isinstance(s, Sheet)}
        for p in self.ports:
            if p.sheet not in sheets:
                raise DesignInputError(f"{self.name}: port {p.name!r} needs sheet {p.sheet!r}")
            sheet = self.shape(p.sheet)
            if isinstance(sheet, Sheet) and sheet.conductor:
                raise DesignInputError(f"{self.name}: port sheet {p.sheet!r} must not be a conductor")
        for r in self.rlcs:
            rlc_sheet = self.shape(r.sheet) if r.sheet in sheets else None
            if not isinstance(rlc_sheet, Sheet) or rlc_sheet.conductor:
                raise DesignInputError(f"{self.name}: lumped element {r.name!r} needs non-conductor sheet {r.sheet!r}")
        conductors = {s.name for s in self.shapes if isinstance(s, Sheet) and s.conductor}
        merged = [n for group in self.merge for n in group]
        if len(set(merged)) != len(merged):
            raise DesignInputError(f"{self.name}: a sheet is in more than one merge group")
        pec_solids = {s.name for s in self.shapes if isinstance(s, Box | Cylinder) and s.material == PEC}
        for group in self.merge:
            if len(group) < 2 or not (set(group) <= conductors or set(group) <= pec_solids):
                raise DesignInputError(
                    f"{self.name}: merge group {group} must name two or more conductor sheets, "
                    "or two or more PEC solids"
                )
        kinds = {sh.name: isinstance(sh, Sheet) for sh in self.shapes}
        port_sheets = {p.sheet for p in self.ports} | {r.sheet for r in self.rlcs}
        for c in self.cuts:
            missing = [n for n in (c.blank, *c.tools) if n not in kinds]
            if missing or not c.tools or c.blank in c.tools:
                raise DesignInputError(f"{self.name}: cut of {c.blank!r} names unknown or repeated shapes {missing}")
            if len({kinds[n] for n in (c.blank, *c.tools)}) != 1:
                raise DesignInputError(f"{self.name}: cut of {c.blank!r} mixes sheets and solids")
            if set(c.tools) & port_sheets:
                raise DesignInputError(f"{self.name}: a port sheet cannot be cut away from {c.blank!r}")
        for s in self.shapes:
            if isinstance(s, Polygon) and any(len(h) < 3 for h in s.holes):
                raise DesignInputError(f"{self.name}: polygon {s.name!r} has a hole with fewer than 3 points")
        vals = self.values()
        lengths = {v.name for v in self.variables if v.unit}
        for owner, e in self.expressions():
            unknown = ex.names(e) - set(vals)
            if unknown:
                raise DesignInputError(f"{self.name}: {owner} refers to unknown variable(s) {sorted(unknown)}")
            ex.evaluate(e, vals)
            bare = ex.bare_offsets(e, lengths)
            if bare:
                raise DesignInputError(
                    f"{self.name}: {owner} adds the plain number(s) {bare} to a length in {e!r}; HFSS would read "
                    "them in metres. Use a variable for the offset."
                )
        for s in self.shapes:
            if isinstance(s, Box):
                if any(ex.evaluate(d, vals) <= 0 for d in s.size):
                    raise DesignInputError(f"{self.name}: box {s.name!r} has a non-positive size")
            elif isinstance(s, Cylinder):
                if ex.evaluate(s.radius, vals) <= 0 or ex.evaluate(s.height, vals) == 0:
                    raise DesignInputError(f"{self.name}: cylinder {s.name!r} has zero size")
            elif isinstance(s, Rectangle) and any(ex.evaluate(d, vals) == 0 for d in s.size):
                raise DesignInputError(f"{self.name}: rectangle {s.name!r} has zero size")
            elif isinstance(s, Circle) and ex.evaluate(s.radius, vals) <= 0:
                raise DesignInputError(f"{self.name}: circle {s.name!r} has a non-positive radius")


def with_real_materials(
    model: Model, conductor: Conductor | None = None, dispersive: Mapping[str, Material] | None = None
) -> Model:
    """``model`` with a finite-conductivity ``conductor`` and dispersive dielectrics.

    ``dispersive`` maps a material's name to the material that replaces it (it may be renamed;
    shapes follow). A fast sweep becomes an interpolating one when a material disperses: a fast
    sweep extrapolates from one solved frequency, which does not follow material that changes
    with frequency.
    """
    swap = dict(dispersive or {})
    unknown = set(swap) - {m.name for m in model.materials}
    if unknown:
        raise DesignInputError(f"{model.name}: no material(s) {sorted(unknown)}")
    rename = {old: new.name for old, new in swap.items()}
    shapes = tuple(
        replace(s, material=rename[s.material]) if isinstance(s, Box | Cylinder) and s.material in rename else s
        for s in model.shapes
    )
    materials = tuple(swap.get(m.name, m) for m in model.materials)
    plan = model.plan
    if any(m.dispersive_at_ghz is not None for m in materials) and plan.sweep_type == "Fast":
        plan = replace(plan, sweep_type="Interpolating")
    return replace(
        model,
        shapes=shapes,
        materials=materials,
        plan=plan,
        conductor=conductor if conductor is not None else model.conductor,
    )
