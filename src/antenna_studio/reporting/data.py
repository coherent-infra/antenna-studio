"""A run folder turned into a report view: every value already formatted, so the HTML and Markdown
templates only lay it out and can never disagree on a number.

Formatting rules (see docs/reports.md): frequency 4 decimals in GHz, dB 2 decimals, lengths 3
decimals in mm, impedance 1 decimal in ohm, percentages 1 decimal, the minus sign for negatives.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from antenna_studio.core.results import PortResponse
from antenna_studio.reporting.method import method_text
from antenna_studio.tuning.checks import MINUS, num, ohms

STATUS = {
    "met": "Targets met",
    "not_met": "Targets not met",
    "not_tuned": "Not tuned",
}

ASSUMPTIONS = [
    "The radiation boundary is a quarter wavelength (at the lowest sweep frequency) from the model.",
    "Connector, feed cable and fabrication tolerances are not modelled.",
]


# ------------------------------------------------------------------ formatting
_HYPHEN_MINUS = re.compile(r"(?<![\w.)])-(?=\.?\d)")
_OHM = re.compile(r"\bohms?\b")


def typo(text: str) -> str:
    """Report typography for text written elsewhere (records, notes): minus signs and Ω."""
    return _OHM.sub("Ω", _HYPHEN_MINUS.sub(MINUS, text))


def aedt_label(versions: dict[str, Any]) -> str:
    release = versions.get("aedt") or "—"
    if versions.get("aedt_student") and "student" not in release.lower():
        release += " Student"
    return str(release)


def f_ghz(f: float | None) -> str:
    return "—" if f is None else f"{f:.4f}"


def db(x: float | None) -> str:
    return "—" if x is None else num(x)


def mm(x: float) -> str:
    return num(x, 3)


def pct(x: float) -> str:
    return num(x, 1)


def duration(seconds: float) -> str:
    s = round(seconds)
    if s < 60:
        return f"{s} s"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m} min {s:02d} s"
    h, m = divmod(m, 60)
    return f"{h} h {m:02d} min"


def _z(pair: list[float] | None) -> str:
    return "—" if pair is None else ohms(complex(pair[0], pair[1]))


def vswr(s11_db: float) -> float:
    g = 10 ** (s11_db / 20)
    return math.inf if g >= 1 else (1 + g) / (1 - g)


# ------------------------------------------------------------------ data
def read_response(path: Path) -> PortResponse | None:
    if not path.is_file():
        return None
    rows = [ln.split(",") for ln in path.read_text(encoding="utf-8").splitlines()[1:] if ln.strip()]
    if len(rows) < 2:
        return None
    f = np.array([float(r[0]) for r in rows])
    s = np.array([float(r[1]) for r in rows])
    z = None
    if all(len(r) >= 4 and r[2] and r[3] for r in rows):
        z = np.array([complex(float(r[2]), float(r[3])) for r in rows])
    return PortResponse(f, s, z)


@dataclass
class Figure:
    number: int
    file: str  # relative to the run folder, e.g. figures/s11.png
    caption: str


@dataclass
class Table:
    header: list[str]
    rows: list[list[str]]
    align: list[str] = field(default_factory=list)  # "l" or "r" per column
    emphasis: set[tuple[int, int]] = field(default_factory=set)  # (row, column) cells to set in bold

    def strong(self, i: int, j: int) -> bool:
        return (i, j) in self.emphasis


@dataclass
class Report:
    run_dir: Path
    kind: str  # "antenna" or "project"
    title: str
    meta: list[tuple[str, str]]
    status: str  # key of STATUS
    verification: tuple[str, str] | None  # (status, detail)
    summary: list[str]
    requirements: Table | None
    inputs: Table
    geometry_note: str
    dimensions: Table
    key_figures: Table
    method: str
    tuned: Table | None  # the tuned parameters: range, start, final, change
    solves: Table | None
    notes: list[str]
    assumptions: list[str]
    files: Table
    versions: Table
    command: str
    figures: dict[str, Figure] = field(default_factory=dict)

    @property
    def status_text(self) -> str:
        return STATUS[self.status]


def _requirements(tuning: dict[str, Any] | None) -> Table | None:
    if not tuning or not tuning.get("checks"):
        return None
    rows = []
    for c in tuning["checks"]:
        result = {True: "PASS", False: "FAIL", None: "INFO"}[c["passed"]]
        rows.append([c["name"], c["target"], c["achieved"], result])
    return Table(["Requirement", "Target", "Achieved", "Result"], rows, ["l", "l", "l", "l"])


def _band_text(band: list[float] | None, f0: float, sweep: tuple[float, float] | None = None) -> str:
    """The −10 dB band around the resonance; an edge at the end of the sweep is not a band edge."""
    if not band:
        return "not reached in the sweep"
    lo, hi = band
    if sweep is not None:
        tol = 1e-6 * (sweep[1] - sweep[0])
        lo_open, hi_open = lo <= sweep[0] + tol, hi >= sweep[1] - tol
        if lo_open and hi_open:
            return f"the whole sweep, {lo:g}–{hi:g} GHz (the band edges lie outside it)"
        if lo_open:
            return f"below the sweep start ({lo:g} GHz) up to {f_ghz(hi)} GHz"
        if hi_open:
            return f"from {f_ghz(lo)} GHz to beyond the sweep end ({hi:g} GHz)"
    return f"{f_ghz(lo)}–{f_ghz(hi)} GHz ({(hi - lo) * 1e3:.0f} MHz, {pct(100 * (hi - lo) / f0)} %)"


def _sweep(d: dict[str, Any], resp: PortResponse | None) -> tuple[float, float] | None:
    if resp is not None:
        return float(resp.f_ghz[0]), float(resp.f_ghz[-1])
    plan = d.get("plan") or {}
    if not plan.get("sweep_ghz"):
        return None
    lo, hi = plan["sweep_ghz"]
    return float(lo), float(hi)


def _wave_port(d: dict[str, Any]) -> bool:
    return bool((d.get("plan") or {}).get("wave_port"))


def _summary(d: dict[str, Any], sweep: tuple[float, float] | None) -> list[str]:
    out: list[str] = []
    res, tun, f0 = d.get("result") or {}, d.get("tuning"), d["f0_ghz"]
    if tun:
        n = tun["solves"]
        out.append(f"Tuned in {n} HFSS solve{'s' if n != 1 else ''} ({duration(d['elapsed_s'])}).")
    elif d["mode"] == "solve":
        out.append(f"Solved once at the synthesized dimensions ({duration(d['elapsed_s'])}).")
    if res:
        band = res.get("band_10db_ghz")
        out.append(
            f"S11 is lowest at {f_ghz(res['f_res_ghz'])} GHz ({db(res['s11_min_db'])} dB) and "
            f"{db(res['s11_at_f0_db'])} dB at {f0:g} GHz; S11 is below −10 dB over {_band_text(band, f0, sweep)}."
        )
        if res.get("peak_gain_dbi") is not None:
            out.append(f"Peak gain {db(res['peak_gain_dbi'])} dBi.")
    if tun:
        failed = [c for c in tun.get("checks", []) if c["passed"] is False]
        if failed:
            parts = [f"{c['name']} {c['achieved']} (target {c['target']})" for c in failed]
            out.append("Not met: " + "; ".join(parts) + ".")
    return out


def _inputs(d: dict[str, Any]) -> Table:
    rows: list[list[str]] = []
    if d["kind"] == "custom":
        rows.append(["Specification", Path(d.get("spec_file") or "spec.json").name])
        rows.append(["Design frequency", f"{d['f0_ghz']:g} GHz"])
        if d.get("band_ghz"):
            lo, hi = d["band_ghz"]
            rows.append(["Band to match", f"{lo:g}–{hi:g} GHz"])
        tg = d.get("targets") or {}
        rows.append(["S11 target", f"{num(tg.get('s11_db', -10.0), 1)} dB"])
        if tg.get("gain_dbi") is not None:
            rows.append(["Peak gain target", f"{num(tg['gain_dbi'], 1)} dBi"])
        for k, m in (d.get("materials") or {}).items():
            rows.append([f"Material {k}", f"εr = {m['er']:g}, tan δ = {m['tand']:g}"])
        rows += _material_rows(d)
        return Table(["Input", "Value"], rows, ["l", "l"])
    if d["kind"] == "project":
        rows += [
            ["Source project", d["source"]],
            ["Design", d.get("design") or "—"],
            ["Setup and port", f"{d.get('setup') or '—'}, port {d.get('port') or '—'}"],
            ["Design frequency", f"{d['f0_ghz']:g} GHz"],
        ]
        if d.get("band_ghz"):
            lo, hi = d["band_ghz"]
            rows.append(["Band to match", f"{lo:g}–{hi:g} GHz"])
        rows.append(["S11 target", f"{num(d['target_db'], 1)} dB"])
        return Table(["Input", "Value"], rows, ["l", "l"])
    rows.append(["Antenna", d["label"]])
    rows.append(["Design frequency", f"{d['f0_ghz']:g} GHz ({d.get('f0_meaning') or 'centre frequency'})"])
    sub = d.get("substrate")
    if sub:
        quoted = f" at {sub['f_spec_ghz']:g} GHz" if sub.get("f_spec_ghz") else ""
        rows.append(
            [
                "Substrate",
                f"{sub['name']}: εr = {sub['er']:g}, tan δ = {sub['tand']:g}{quoted}, thickness {sub['h_mm']:g} mm",
            ]
        )
    else:
        rows.append(["Substrate", "none (free space)"])
    rows += _material_rows(d)
    for k, v in sorted((d.get("params") or {}).items()):
        rows.append([k, f"{v}"])
    return Table(["Input", "Value"], rows, ["l", "l"])


def _material_rows(d: dict[str, Any]) -> list[list[str]]:
    """Conductors and dielectric model; runs from before these options were ideal."""
    mo = d.get("material_options") or {}
    rows = [["Conductors", mo.get("conductor_label") or "perfect conductor (lossless)"]]
    if mo.get("dispersive"):
        text = "frequency-dependent (Djordjevic–Sarkar)"
        at = mo.get("board_at_f0")
        if at:
            text += f"; at {d['f0_ghz']:g} GHz εr = {at['er']:.3f}, tan δ = {at['tand']:.4f}"
        rows.append(["Dielectrics", text])
    elif d.get("substrate") or d.get("materials"):
        rows.append(["Dielectrics", "constant εr and tan δ over the sweep"])
    return rows


def _dimensions(d: dict[str, Any]) -> Table:
    start_label = "Synthesized" if d["kind"] == "antenna" else "Start"
    rows = []
    for v in d.get("variables", []):
        unit = v["unit"] or "—"
        a, b = v["start"], v["final"]
        fmt = mm if v["unit"] == "mm" else (lambda x: num(x, 4))
        change = "—" if abs(b - a) < 1e-9 * max(1.0, abs(a)) else f"{num(100 * (b - a) / a, 1, sign=True)} %"
        name = v["name"] + (" *" if v.get("tuned") else "")
        rows.append([name, typo(v["description"]) or "—", unit, fmt(a), fmt(b), change])
    return Table(["Name", "Description", "Unit", start_label, "Final", "Change"], rows, ["l", "l", "l", "r", "r", "r"])


def _key_figures(d: dict[str, Any], resp: PortResponse | None, sweep: tuple[float, float] | None) -> Table:
    res, f0 = d.get("result") or {}, d["f0_ghz"]
    rows: list[list[str]] = []
    if res:
        rows.append(["S11 minimum", f"{db(res['s11_min_db'])} dB at {f_ghz(res['f_res_ghz'])} GHz"])
        rows.append([f"S11 at {f0:g} GHz", f"{db(res['s11_at_f0_db'])} dB"])
        rows.append([f"VSWR at {f0:g} GHz", f"{vswr(res['s11_at_f0_db']):.2f}"])
        rows.append(["Below −10 dB", _band_text(res.get("band_10db_ghz"), f0, sweep)])
        if not _wave_port(d):  # a wave port's impedance is the mode's, not comparable with 50 ohm
            rows.append([f"Input impedance at {f0:g} GHz", _z(res.get("zin_at_f0_ohm"))])
        if res.get("peak_gain_dbi") is not None:
            plan = d.get("plan") or {}
            at = f" at {plan['f_adapt_ghz']:g} GHz" if plan.get("f_adapt_ghz") else ""
            rows.append(["Peak gain", f"{db(res['peak_gain_dbi'])} dBi{at}"])
    its = (d.get("tuning") or {}).get("iterations") or []
    if its and its[-1].get("axial_ratio_db") is not None:
        rows.append([f"Axial ratio at {f0:g} GHz (boresight)", f"{db(its[-1]['axial_ratio_db'])} dB"])
    return Table(["Quantity", "Value"], rows, ["l", "l"])


def _value(v: dict[str, Any], x: float) -> str:
    return mm(x) if v["unit"] == "mm" else num(x, 4)


def _tuned(d: dict[str, Any]) -> Table | None:
    """Only the tuned parameters: what each sets, the range it could move in, and where it ended."""
    if not d.get("tuning"):
        return None
    rows = []
    for v in d.get("variables", []):
        if not v.get("tuned"):
            continue
        a, b, unit = v["start"], v["final"], v["unit"]
        u = f" {unit}" if unit else ""
        rng = v.get("range")
        rng_text = f"{_value(v, rng[0])} – {_value(v, rng[1])}{u}" if rng else "—"
        moved = abs(b - a) >= 1e-9 * max(1.0, abs(a))
        change = f"{num(100 * (b - a) / a, 1, sign=True)} %" if moved and a else "unchanged"
        rows.append(
            [v["name"], typo(v["description"]) or "—", rng_text, f"{_value(v, a)}{u}", f"{_value(v, b)}{u}", change]
        )
    if not rows:
        return None
    start = "Synthesized" if d["kind"] == "antenna" else "Start"
    return Table(["Parameter", "Sets", "Allowed range", start, "Final", "Change"], rows, ["l", "l", "l", "r", "r", "r"])


def _solves(d: dict[str, Any]) -> Table | None:
    tun = d.get("tuning")
    if not tun or not tun.get("iterations"):
        return None
    its = tun["iterations"]
    units = {v["name"]: v["unit"] for v in d.get("variables", [])}
    key = "values_mm" if "values_mm" in its[0] else "values"
    names = list(its[0][key])
    ar = any(it.get("axial_ratio_db") is not None for it in its)
    header = ["Solve", *(f"{n} ({units.get(n) or '—'})" for n in names), "S11 min at (GHz)", "S11 at f0 (dB)"]
    if ar:
        header.append("AR at f0 (dB)")
    rows = []
    changed: set[tuple[int, int]] = set()
    prev: dict[str, float] = {}
    for i, it in enumerate(its, 1):
        vals = it[key]
        cells = [str(i)]
        for j, n in enumerate(names, 1):
            x = vals.get(n)
            cells.append("—" if x is None else (mm(x) if units.get(n) == "mm" else num(x, 4)))
            if prev and x is not None and abs(x - prev.get(n, x)) > 1e-9:
                changed.add((i - 1, j))  # changed in this solve
        cells.append(f_ghz(it.get("f_res_ghz")))
        cells.append(db(it.get("s11_at_f0_db")))
        if ar:
            cells.append(db(it.get("axial_ratio_db")))
        rows.append(cells)
        prev = {k: v for k, v in vals.items() if v is not None}
    return Table(header, rows, ["r"] * len(header), changed)


def _files(d: dict[str, Any], run_dir: Path) -> Table:
    described = [
        (Path(d["project"]).name, "AEDT project with the final dimensions"),
        ("spec.json", "the antenna specification this run was built from"),
        ("result.json", "inputs, variables, tuning steps, requirements and key figures"),
        ("s11.csv", "final solve: frequency (GHz), |S11| (dB), Re and Im Zin (Ω)"),
        ("run.log", "log of the run"),
        ("report.html", "this report"),
        ("report.md", "this report, Markdown"),
    ]
    rows = [[name, what] for name, what in described if (run_dir / name).exists() or name.startswith("report.")]
    return Table(["File", "Contents"], rows, ["l", "l"])


def _versions(d: dict[str, Any]) -> Table:
    v = d.get("versions") or {}
    aedt = aedt_label(v)
    rows = [
        ["Antenna Studio", v.get("antenna_studio") or "—"],
        ["AEDT", aedt],
        ["PyAEDT", v.get("pyaedt") or "—"],
        ["Python", v.get("python") or "—"],
    ]
    return Table(["Software", "Version"], rows, ["l", "l"])


def _assumptions(d: dict[str, Any]) -> list[str]:
    if d["kind"] == "project":
        return [
            "The model, materials and boundaries are those of the source project. The run changed only the "
            "tuned variables, the setup's adaptive frequency, and added its own frequency sweep.",
        ]
    plan = d.get("plan") or {}
    mo = d.get("material_options") or {}
    if mo.get("conductivity_s_per_m"):
        metal = (
            f"Conductors are {mo['conductor_label']}: conductor loss is included (sheets as a surface "
            "impedance, solids and wires as bulk metal; surface roughness is not modelled)."
        )
    else:
        metal = "Conductors are perfect electric conductors: conductor loss is not included."
    dielectric = (
        " Dielectric εr and tan δ follow frequency (Djordjevic–Sarkar)."
        if mo.get("dispersive")
        else " Dielectric loss (tan δ) is included, constant over the sweep."
    )
    out = [metal + dielectric, *ASSUMPTIONS]
    if plan:
        lo, hi = plan["sweep_ghz"]
        out.insert(
            0,
            f"Adaptive mesh at {plan['f_adapt_ghz']:g} GHz (up to {plan['max_passes']} passes, ΔS ≤ "
            f"{plan['max_delta_s']:g}); {plan['sweep_type'].lower()} sweep {lo:.4g}–{hi:.4g} GHz, "
            f"{plan['sweep_points']} points.",
        )
        ref = "the mode impedance of the wave port" if plan.get("wave_port") else "50 Ω (lumped port)"
        out.insert(1, f"S11 is referenced to {ref}.")
    return out


def load(run_dir: str | Path) -> tuple[Report, dict[str, Any], PortResponse | None]:
    """The report view of a run folder, the run's data, and its final response."""
    run_dir = Path(run_dir)
    d: dict[str, Any] = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    d.setdefault("kind", "antenna")
    d.setdefault("mode", "tune" if d.get("tuning") else "solve")
    d.setdefault("label", d.get("antenna", run_dir.name))
    resp = read_response(run_dir / "s11.csv")
    tun = d.get("tuning")
    status = "not_tuned" if not tun else ("met" if tun["success"] else "not_met")
    aedt = aedt_label(d.get("versions") or {})
    meta = [("Run", run_dir.name), ("Date", d.get("started") or "—"), ("AEDT", aedt)]
    if d["kind"] == "project":
        title = f"{d['label']} ({d.get('design') or 'design'}), {d['f0_ghz']:g} GHz"
        verif = None
        geometry_note = "The geometry is the source project's; its tuned variables are listed below."
    else:
        title = f"{d['label']}, {d['f0_ghz']:g} GHz"
        ver = d.get("verification")
        verif = (ver["status"], typo(ver["detail"])) if ver else None
        geometry_note = ""
    notes = [typo(n) for n in d.get("notes") or []]
    rep = Report(
        run_dir=run_dir,
        kind=d["kind"],
        title=title,
        meta=meta,
        status=status,
        verification=verif,
        summary=_summary(d, _sweep(d, resp)),
        requirements=_requirements(tun),
        inputs=_inputs(d),
        geometry_note=geometry_note,
        dimensions=_dimensions(d),
        key_figures=_key_figures(d, resp, _sweep(d, resp)),
        method=method_text((tun or {}).get("tuner", "")),
        tuned=_tuned(d),
        solves=_solves(d),
        notes=notes,
        assumptions=_assumptions(d),
        files=_files(d, run_dir),
        versions=_versions(d),
        command=d.get("command") or "",
    )
    return rep, d, resp


__all__ = ["MINUS", "Figure", "Report", "Table", "load"]
