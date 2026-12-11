"""Draw a :class:`~antenna_studio.core.geometry.Model` in HFSS through PyAEDT.

Written against the current PyAEDT API (``ansys.aedt.core``). Every geometry coordinate is
passed as an expression over HFSS design variables, so changing a variable later re-draws all
dependent shapes. Port integration lines are evaluated to numbers when the port is created:
tuners must not change variables that move a port (checked by :func:`check_tunable`).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from antenna_studio.core import expr as ex
from antenna_studio.core.errors import DesignInputError, SolverError
from antenna_studio.core.geometry import (
    BUILTIN_MATERIALS,
    PEC,
    Box,
    Circle,
    Cylinder,
    Model,
    Polygon,
    Sheet,
    WavePort,
    WirePath,
)

log = logging.getLogger(__name__)

SETUP = "Setup1"
SWEEP = "Sweep1"
SPHERE = "Infinite Sphere1"
RADIATION = "Rad1"
PEC_SHEETS = "PEC_sheets"
METAL_SHEETS = "Metal_sheets"  # finite-conductivity boundary on conductor sheets


_PLANE = {"XY": "XY", "YZ": "YZ", "XZ": "ZX"}  # PyAEDT names the x-z plane ZX


def _e(value: ex.Expr) -> str:
    """An expression as HFSS text. Numbers are written in full precision; HFSS reads them in model units."""
    return value if isinstance(value, str) else f"{float(value):.12g}"


def _pt(point: Iterable[ex.Expr]) -> list[str]:
    return [_e(v) for v in point]


def check_tunable(model: Model, variables: Iterable[str]) -> None:
    """Raise if any tuned variable moves a port (port lines are fixed when the port is created)."""
    port_vars = {n for p in model.ports for e in (*p.start, *p.end) for n in ex.names(e)}
    clash = port_vars & set(variables)
    if clash:
        raise DesignInputError(f"{model.name}: tuned variable(s) {sorted(clash)} would move a port")


def _cut_holes(hfss: Any, s: Polygon) -> None:
    holes = []
    for i, outline in enumerate(s.holes, start=1):
        name = f"{s.name}_hole{i}"
        if not hfss.modeler.create_polyline(
            [_pt(p) for p in outline], cover_surface=True, close_surface=True, name=name
        ):
            raise SolverError(f"HFSS could not create hole {name!r}")
        holes.append(name)
    if not hfss.modeler.subtract(s.name, holes, keep_originals=False):
        raise SolverError(f"HFSS could not cut the holes out of {s.name!r}")


def render(hfss: Any, model: Model) -> None:
    """Create variables, materials, shapes, ports, open region, far-field sphere, setup and sweep."""
    model.validate()
    hfss.modeler.model_units = "mm"
    for v in model.variables:  # in order, so a derived variable's inputs already exist
        hfss[v.name] = v.expr if v.expr is not None else f"{v.value:.12g}{v.unit}"
    for m in model.materials:
        if m.name in BUILTIN_MATERIALS:
            continue
        mat = hfss.materials.add_material(m.name)
        if not mat:
            raise SolverError(f"HFSS refused material {m.name!r}")
        if m.dispersive_at_ghz is None:
            mat.permittivity = m.er
            mat.dielectric_loss_tangent = m.tand
        # er(Freq) and conductivity(Freq); the loss is in the conductivity, so tand stays 0
        elif not mat.set_djordjevic_sarkar_model(dk=m.er, df=m.tand, frequency=m.dispersive_at_ghz * 1e9):
            raise SolverError(f"HFSS refused the dispersive model of material {m.name!r}")
    metal = PEC  # what PEC solids and wires are made of
    if model.conductor is not None:
        metal = f"metal_{model.conductor.conductivity:.4g}".replace(".", "p").replace("+", "")
        mat = hfss.materials.add_material(metal)
        if not mat:
            raise SolverError(f"HFSS refused material {metal!r}")
        mat.conductivity = model.conductor.conductivity

    sheets: list[str] = []
    for s in model.shapes:
        if isinstance(s, Box):
            material = metal if s.material == PEC else s.material
            obj = hfss.modeler.create_box(_pt(s.origin), _pt(s.size), name=s.name, material=material)
        elif isinstance(s, Cylinder):
            obj = hfss.modeler.create_cylinder(
                s.axis,
                _pt(s.origin),
                _e(s.radius),
                _e(s.height),
                num_sides=s.segments,
                name=s.name,
                material=metal if s.material == PEC else s.material,
            )
        elif isinstance(s, Polygon):
            obj = hfss.modeler.create_polyline(
                [_pt(p) for p in s.points], cover_surface=True, close_surface=True, name=s.name
            )
            if obj and s.holes:
                _cut_holes(hfss, s)
        elif isinstance(s, WirePath):
            obj = hfss.modeler.create_polyline(
                [_pt(p) for p in s.points],
                name=s.name,
                material=metal,
                xsection_type="Circle",
                xsection_width=f"2*({_e(s.radius)})",
                xsection_num_seg=s.segments,
            )
        elif isinstance(s, Circle):
            obj = hfss.modeler.create_circle(_PLANE[s.plane], _pt(s.center), _e(s.radius), name=s.name)
        else:
            obj = hfss.modeler.create_rectangle(s.plane, _pt(s.origin), [_e(x) for x in s.size], name=s.name)
        if not obj:
            raise SolverError(f"HFSS could not create {type(s).__name__.lower()} {s.name!r}")
        if isinstance(s, Sheet) and s.conductor:
            sheets.append(s.name)
    for c in model.cuts:
        if not hfss.modeler.subtract(c.blank, list(c.tools), keep_originals=False):
            raise SolverError(f"HFSS could not cut {', '.join(c.tools)} from {c.blank!r}")
        sheets = [n for n in sheets if n not in c.tools]
    for group in model.merge:
        if not hfss.modeler.unite(list(group)):
            raise SolverError(f"HFSS could not unite {', '.join(group)}")
        gone = set(group[1:])
        sheets = [n for n in sheets if n not in gone]
    if sheets and model.conductor is None and not hfss.assign_perfecte_to_sheets(sheets, name=PEC_SHEETS):
        raise SolverError("HFSS could not make the conductor sheets perfect electric conductors")
    if sheets and model.conductor is not None:
        # a surface impedance on both sides of each sheet: a thin metal layer, not a perfect one
        ok = hfss.assign_finite_conductivity(
            sheets, conductivity=model.conductor.conductivity, is_two_side=True, name=METAL_SHEETS
        )
        if not ok:
            raise SolverError("HFSS could not give the conductor sheets a finite conductivity")

    values = model.values()
    for p in model.ports:
        line = [[ex.evaluate(e, values) for e in p.start], [ex.evaluate(e, values) for e in p.end]]
        if isinstance(p, WavePort):
            ok = hfss.wave_port(p.sheet, integration_line=line, modes=1, name=p.name, renormalize=False)
        else:
            ok = hfss.lumped_port(p.sheet, integration_line=line, impedance=p.impedance_ohm, name=p.name)
        if not ok:
            raise SolverError(f"HFSS could not create port {p.name!r}")

    for r in model.rlcs:
        line = [[ex.evaluate(e, values) for e in r.start], [ex.evaluate(e, values) for e in r.end]]
        props = {
            "Objects": [r.sheet],
            "CurrentLine": {"Start": [f"{v:.12g}mm" for v in line[0]], "End": [f"{v:.12g}mm" for v in line[1]]},
            "RLC Type": "Parallel",
            "UseResist": True,
            "Resistance": r.resistance,  # a variable name, so the state can change between solves
            "UseCap": True,
            "Capacitance": r.capacitance,
        }
        # PyAEDT's assign_lumped_rlc_to_sheet appends units to the value, which breaks variable names
        if not hfss._create_boundary(r.name, props, "Lumped RLC"):
            raise SolverError(f"HFSS could not create lumped element {r.name!r}")

    plan = model.plan
    pad = plan.pad
    region = hfss.modeler.create_air_region(
        x_pos=pad, y_pos=pad, z_pos=pad, x_neg=pad, y_neg=pad, z_neg=pad, is_percentage=False
    )
    if not region or not hfss.assign_radiation_boundary_to_objects(region.name, name=RADIATION):
        raise SolverError("HFSS could not create the radiation boundary")
    if plan.far_field and not hfss.insert_infinite_sphere(
        phi_start=0, phi_stop=360, phi_step=2, theta_start=0, theta_stop=180, theta_step=2, name=SPHERE
    ):
        log.warning("could not create the far-field sphere; add one in HFSS to see patterns")

    setup = hfss.create_setup(
        SETUP, Frequency=f"{plan.f_adapt_ghz:.12g}GHz", MaximumPasses=plan.max_passes, MaxDeltaS=plan.max_delta_s
    )
    if not setup:
        raise SolverError("HFSS could not create the solution setup")
    sweep = hfss.create_linear_count_sweep(
        SETUP,
        "GHz",
        plan.sweep_start_ghz,
        plan.sweep_stop_ghz,
        plan.sweep_points,
        name=SWEEP,
        save_fields=plan.sweep_fields,
        sweep_type=plan.sweep_type,
    )
    if not sweep:
        raise SolverError("HFSS could not create the frequency sweep")
    if model.conductor is not None:
        log.info("conductors: %s, %.3g S/m", model.conductor.name, model.conductor.conductivity)
    log.info(
        "model %r drawn: %d shapes, %d port(s), sweep %.3g-%.3g GHz (%d points, %s)",
        model.name,
        len(model.shapes),
        len(model.ports),
        plan.sweep_start_ghz,
        plan.sweep_stop_ghz,
        plan.sweep_points,
        plan.sweep_type,
    )
