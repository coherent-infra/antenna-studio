"""End-to-end runs: build an antenna in HFSS, optionally solve or tune it, and save the results.

Every run gets its own folder (``<projects dir>/<antenna>_<f0>GHz_<timestamp>/``) holding the
AEDT project, ``run.log``, ``result.json`` and ``s11.png``. All run state lives in a
:class:`RunContext` passed explicitly, so two runs in one process cannot interfere.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from antenna_studio import registry, verification
from antenna_studio.config.settings import Settings
from antenna_studio.core.errors import RunCancelledError, SolverError
from antenna_studio.core.geometry import Model, WavePort
from antenna_studio.core.models import DesignRequest, MaterialOptions
from antenna_studio.core.results import PortResponse
from antenna_studio.tuning.project import TunedVar
from antenna_studio.tuning.ranges import knob_ranges
from antenna_studio.tuning.resonance import TuneResult
from antenna_studio.utils.system import check_disk_space

log = logging.getLogger(__name__)
PKG_LOGGER = "antenna_studio"


@dataclass
class RunContext:
    """Folder, name and log of one run."""

    out_dir: Path
    name: str
    started: float = field(default_factory=time.time)
    _handler: logging.Handler | None = field(default=None, repr=False)

    @classmethod
    def create(cls, base_dir: Path, request: DesignRequest) -> RunContext:
        return cls.named(base_dir, f"{request.antenna}_{request.f0_ghz:g}GHz".replace(".", "p"))

    @classmethod
    def named(cls, base_dir: Path, prefix: str) -> RunContext:
        name = f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}"
        out = Path(base_dir) / name
        n = 1
        while out.exists():  # two runs in the same second
            n += 1
            out = Path(base_dir) / f"{name}_{n}"
        out.mkdir(parents=True)
        return cls(out, out.name)

    @property
    def project_path(self) -> Path:
        return self.out_dir / f"{self.name}.aedt"

    def __enter__(self) -> RunContext:
        handler = logging.FileHandler(self.out_dir / "run.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
        handler.setLevel(logging.INFO)
        pkg = logging.getLogger(PKG_LOGGER)
        pkg.addHandler(handler)
        if pkg.level == logging.NOTSET or pkg.level > logging.INFO:
            pkg.setLevel(logging.INFO)
        self._handler = handler
        return self

    def __exit__(self, *exc: object) -> None:
        if self._handler is not None:
            logging.getLogger(PKG_LOGGER).removeHandler(self._handler)
            self._handler.close()
            self._handler = None

    @property
    def elapsed_s(self) -> float:
        return time.time() - self.started


@contextlib.contextmanager
def working_dir(path: Path) -> Iterator[None]:
    """Run AEDT from the run folder: it writes batch logs into the current directory."""
    old = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old)


StopCheck = Callable[[], bool]


class _Stoppable:
    """Wraps a solver so a run can be cancelled between solves: ``stop()`` is checked before each one."""

    def __init__(self, solver: Any, stop: StopCheck) -> None:
        self._solver = solver
        self._stop = stop

    def __getattr__(self, name: str) -> Any:
        return getattr(self._solver, name)

    def solve(self) -> PortResponse:
        if self._stop():
            raise RunCancelledError("cancelled before the next solve")
        result: PortResponse = self._solver.solve()
        return result


def _stoppable(solver: Any, stop: StopCheck | None) -> Any:
    return solver if stop is None else _Stoppable(solver, stop)


@dataclass
class RunResult:
    request: DesignRequest
    model: Model
    ctx: RunContext
    check: verification.Verification | None = None
    response: PortResponse | None = None
    tune: TuneResult | None = None
    files: list[Path] = field(default_factory=list)
    mode: str = "build"
    label: str = ""
    f0_meaning: str = ""
    tuner: str = ""  # tuner class name
    knobs: list[str] = field(default_factory=list)
    ranges: dict[str, tuple[float, float]] = field(default_factory=dict)  # allowed range of each tuned variable
    peak_gain_dbi: float | None = None
    versions: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        final = self.tune.values if self.tune is not None else {}
        out: dict[str, Any] = {
            "kind": "antenna",
            "mode": self.mode,
            "started": time.strftime("%Y-%m-%d %H:%M", time.localtime(self.ctx.started)),
            "label": self.label,
            "f0_meaning": self.f0_meaning,
            "command": command_line(self.request, self.mode),
            "versions": self.versions,
            "variables": [
                {
                    "name": v.name,
                    "unit": v.unit,
                    "description": v.description,
                    "start": v.value,
                    "final": final.get(v.name, v.value),
                    "tuned": v.name in self.knobs,
                    "range": list(self.ranges[v.name]) if v.name in self.ranges else None,
                }
                for v in self.model.variables
            ],
            "plan": {
                "f_adapt_ghz": self.model.plan.f_adapt_ghz,
                "sweep_ghz": [self.model.plan.sweep_start_ghz, self.model.plan.sweep_stop_ghz],
                "sweep_points": self.model.plan.sweep_points,
                "sweep_type": self.model.plan.sweep_type,
                "max_passes": self.model.plan.max_passes,
                "max_delta_s": self.model.plan.max_delta_s,
                "wave_port": any(type(pt).__name__ == "WavePort" for pt in self.model.ports),
            },
            "antenna": self.request.antenna,
            "f0_ghz": self.request.f0_ghz,
            "substrate": self.request.substrate.model_dump() if self.request.substrate else None,
            "material_options": material_summary(self.request),
            "params": self.request.params,
            "project": str(self.ctx.project_path),
            "elapsed_s": round(self.ctx.elapsed_s, 1),
            "start_values_mm": {v.name: v.value for v in self.model.variables},
            "notes": list(self.model.notes),
        }
        if self.check is not None:
            out["verification"] = {
                "variant": self.check.variant,
                "status": self.check.status,
                "detail": self.check.detail,
            }
        r = self.response
        if r is not None:
            bw = r.band(-10.0)
            out["result"] = {
                "f_res_ghz": round(r.f_res_ghz, 5),
                "s11_min_db": round(r.s11_min_db, 2),
                "s11_at_f0_db": round(r.s11_at(self.request.f0_ghz), 2),
                "band_10db_ghz": [round(bw[0], 5), round(bw[1], 5)] if bw else None,
                "zin_at_res_ohm": _complex(r.zin_at(r.f_res_ghz)),
                "zin_at_f0_ohm": _complex(r.zin_at(self.request.f0_ghz)),
                "peak_gain_dbi": None if self.peak_gain_dbi is None else round(self.peak_gain_dbi, 2),
            }
        t = self.tune
        if t is not None:
            out["tuning"] = {
                "tuner": self.tuner,
                "knobs": self.knobs,
                "success": t.success,
                "message": t.message,
                "checks": [c.as_dict() for c in t.checks],
                "measured": {k: round(v, 4) for k, v in t.measured.items()},
                "solves": t.solves,
                "final_values_mm": {k: round(v, 4) for k, v in t.values.items()},
                "iterations": [
                    {
                        "values_mm": {k: round(v, 4) for k, v in it.values.items()},
                        "f_res_ghz": round(it.f_res_ghz, 5),
                        "s11_min_db": round(it.s11_min_db, 2),
                        "s11_at_f0_db": round(it.s11_f0_db, 2),
                        "zin_ohm": _complex(it.zin_ohm),
                        **({"metric": round(it.metric, 3)} if it.metric is not None else {}),
                        **({"axial_ratio_db": round(it.axial_ratio_db, 2)} if it.axial_ratio_db is not None else {}),
                    }
                    for it in t.iterations
                ],
            }
        out["files"] = [str(p) for p in self.files]
        return out


def command_line(request: DesignRequest, mode: str) -> str:
    """The CLI command that repeats a run (``build``, ``solve`` or ``tune``)."""
    parts = ["antenna-studio", mode, request.antenna, "--f0", f"{request.f0_ghz:g}GHz"]
    sub = request.substrate
    if sub is not None:
        name = f'"{sub.name}"' if " " in sub.name else sub.name
        parts += ["--substrate", name, "--h", f"{sub.h_mm:g}mm"]
        if sub.name.lower() == "custom":
            parts += ["--er", f"{sub.er:g}", "--tand", f"{sub.tand:g}"]
    for k, v in sorted(request.params.items()):
        parts += ["-p", f"{k}={v}"]
    return " ".join(parts + material_flags(request.materials))


def custom_materials(model: Model, opts: MaterialOptions, f0_ghz: float) -> Model:
    """A specification's model with the material options: its dielectrics are taken as quoted at f0."""
    from antenna_studio.core.geometry import Conductor, Material, with_real_materials

    sigma = opts.conductivity
    conductor = Conductor(opts.conductor, sigma) if sigma is not None else None
    dispersive: dict[str, Material] = {}
    if opts.dispersive:
        for m in model.materials:
            if m.tand > 0 and m.dispersive_at_ghz is None:
                name = f"{m.name}_ds{f0_ghz:g}GHz".replace(".", "p")
                dispersive[m.name] = Material(name, m.er, m.tand, dispersive_at_ghz=f0_ghz)
    if conductor is None and not dispersive:
        return model
    return with_real_materials(model, conductor, dispersive)


def options_summary(opts: MaterialOptions) -> dict[str, Any]:
    from antenna_studio.materials import conductors

    return {
        "conductor": opts.conductor,
        "conductor_label": conductors.label(opts.conductor),
        "conductivity_s_per_m": opts.conductivity,
        "dispersive": opts.dispersive,
    }


def material_flags(opts: MaterialOptions) -> list[str]:
    """CLI options that repeat ``opts`` (none for ideal materials)."""
    flags = [] if opts.conductor == "pec" else ["--conductor", opts.conductor]
    return flags + (["--dispersive"] if opts.dispersive else [])


def material_summary(request: DesignRequest) -> dict[str, Any]:
    """How real the run's materials were, for result.json and the report."""
    out = options_summary(request.materials)
    opts = request.materials
    board = request.design_substrate
    if opts.dispersive and board is not None and request.substrate is not None:
        out["board_at_f0"] = {"er": round(board.er, 4), "tand": round(board.tand, 5)}
    return out


def save_response_csv(resp: PortResponse, path: Path) -> Path:
    """Frequency, |S11| and Zin of a solve, one row per frequency point."""
    lines = ["f_ghz,s11_db,re_zin_ohm,im_zin_ohm"]
    z = resp.zin
    for i, f in enumerate(resp.f_ghz):
        re_z = f"{z[i].real:.6g}" if z is not None else ""
        im_z = f"{z[i].imag:.6g}" if z is not None else ""
        lines.append(f"{f:.6f},{resp.s11_db[i]:.5f},{re_z},{im_z}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def project_command_line(q: Any) -> str:
    """The CLI command that repeats a ``tune-project`` run."""
    path = str(q.path)
    parts = ["antenna-studio", "tune-project", f'"{path}"' if " " in path else path, "--f0", f"{q.f0_ghz:g}GHz"]
    for v in q.variables:
        spec = v.name + (":freq" if v.frequency else "")
        if v.lo is not None and v.hi is not None:
            spec += f"={v.lo:g}:{v.hi:g}"
        parts += ["--var", spec]
    if q.band_ghz:
        parts += ["--band", f"{q.band_ghz[0]:g}:{q.band_ghz[1]:g}"]
    for flag, value in (("--design", q.design), ("--setup", q.setup), ("--port", q.port)):
        if value:
            parts += [flag, f'"{value}"' if " " in value else value]
    if q.target_db != -10.0:
        parts += ["--target-db", f"{q.target_db:g}"]
    if q.keep_adaptive:
        parts.append("--keep-adaptive")
    return " ".join(parts)


def _versions(install: Any, backend: Any) -> dict[str, Any]:
    import platform

    import antenna_studio

    return {
        "antenna_studio": antenna_studio.__version__,
        "python": platform.python_version(),
        "pyaedt": getattr(backend, "version", None),
        "aedt": getattr(install, "release", None),
        "aedt_student": bool(getattr(install, "student", False)),
    }


def _write_report(out_dir: Path, files: list[Path]) -> None:
    """Write the design report; a report problem must never fail the run that produced the data."""
    try:
        from antenna_studio.reporting import write_report

        files.extend(write_report(out_dir))
    except Exception as e:  # report generation is secondary to the run's own results
        log.warning("the design report could not be written: %s", e)


def _complex(z: complex | None) -> list[float] | None:
    return None if z is None else [round(z.real, 2), round(z.imag, 2)]


def save_s11_plot(resp: PortResponse, f0_ghz: float, path: Path, title: str) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7, 4))
    try:
        ax.plot(resp.f_ghz, resp.s11_db, lw=1.6)
        ax.axvline(f0_ghz, color="0.5", ls="--", lw=1, label=f"target {f0_ghz:g} GHz")
        ax.axhline(-10, color="0.7", ls=":", lw=1)
        ax.plot(
            [resp.f_res_ghz],
            [resp.s11_min_db],
            "o",
            ms=5,
            label=f"{resp.s11_min_db:.1f} dB at {resp.f_res_ghz:.4g} GHz",
        )
        ax.set_xlabel("Frequency (GHz)")
        ax.set_ylabel("|S11| (dB)")
        ax.set_title(title)
        ax.grid(alpha=0.3)
        ax.legend(loc="lower left")
        fig.tight_layout()
        fig.savefig(path, dpi=120)
    finally:
        plt.close(fig)
    return path


def run(
    request: DesignRequest,
    settings: Settings,
    *,
    mode: str = "build",
    graphical: bool | None = None,
    cores: int | None = None,
    stop: StopCheck | None = None,
) -> RunResult:
    """``mode``: ``build`` (draw only), ``solve`` (draw and solve once) or ``tune``."""
    from antenna_studio.solver.aedt import compat, discovery
    from antenna_studio.solver.aedt.backend import AedtSolver
    from antenna_studio.solver.aedt.render import check_tunable, render
    from antenna_studio.solver.aedt.reports import add_result_plots
    from antenna_studio.solver.aedt.session import AedtSession, SessionOptions

    if mode not in ("build", "solve", "tune"):
        raise ValueError(f"unknown mode {mode!r}")
    antenna = registry.get(request.antenna)
    model = antenna.model(request)
    tuner = antenna.tuner(request, model) if mode == "tune" else None
    if tuner is not None:
        check_tunable(model, tuner.knobs)

    backend = compat.require_backend()
    install = discovery.select_install(
        discovery.find_installs(explicit_root=settings.aedt.root), settings.aedt.version, settings.aedt.student
    )
    if backend.name == compat.OLDER:
        from antenna_studio.core.errors import NotAvailableYetError

        raise NotAvailableYetError("building models with the older PyAEDT API (AEDT 2022 R1) is not available yet")

    check = verification.lookup(antenna.variant(request))
    for w in check_disk_space(settings.projects.dir, settings.projects.min_free_gb):
        log.warning(w)
    non_graphical = settings.aedt.non_graphical if graphical is None else not graphical
    ctx = RunContext.create(settings.projects.dir, request)
    result = RunResult(request, model, ctx, check, mode=mode, label=antenna.label, f0_meaning=antenna.f0_meaning)
    result.versions = _versions(install, backend)
    if tuner is not None:
        result.tuner, result.knobs = type(tuner).__name__, list(tuner.knobs)
        result.ranges = knob_ranges(tuner, {v.name: v.value for v in model.variables})
    with ctx, working_dir(ctx.out_dir):
        log.info(
            "run %s: %s at %g GHz, mode %s, AEDT %s", ctx.name, antenna.label, request.f0_ghz, mode, install.release
        )
        for note in model.notes:
            log.info("note: %s", note)
        if check.status != "verified":
            log.warning(
                "%s has not been verified in a real HFSS solve yet (%s); treat its results as unconfirmed. "
                "See docs/verification.md to help confirm it.",
                check.variant,
                check.detail,
            )
        with AedtSession(install, SessionOptions(non_graphical=non_graphical), backend=backend) as session:
            hfss = session.open(ctx.project_path, "antenna")
            render(hfss, model)
            session.save()
            if mode != "build":
                solver = _stoppable(AedtSolver(hfss, model, cores=cores, batch_log=ctx.out_dir / "batch.log"), stop)
                if tuner is not None:
                    start = {k: model.variable(k).value for k in tuner.knobs}
                    result.tune = tuner.run(solver, start)
                    result.tune.checks = tuner.checks(result.tune)
                    result.response = result.tune.response
                    log.info("tuning: %s", result.tune.message)
                else:
                    result.response = solver.solve()
                if model.plan.far_field:
                    try:
                        result.peak_gain_dbi = solver.peak_gain_db()
                    except Exception as e:  # the gain is a report figure, never a reason to fail the run
                        log.warning("could not read the peak gain: %s", e)
            add_result_plots(hfss, model, tuner.knobs if tuner is not None and mode != "build" else ())
            session.save()
        if result.response is not None:
            title = f"{antenna.label}, {request.f0_ghz:g} GHz" + (" (tuned)" if result.tune else "")
            result.files.append(save_s11_plot(result.response, request.f0_ghz, ctx.out_dir / "s11.png", title))
            result.files.append(save_response_csv(result.response, ctx.out_dir / "s11.csv"))
        summary_path = ctx.out_dir / "result.json"
        result.files.append(summary_path)
        summary = result.summary()  # one summary, so result.json and the report agree
        summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        if result.response is not None:
            _write_report(ctx.out_dir, result.files)
            summary["files"] = [str(f) for f in result.files]
            summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        log.info("run finished in %.0f s", ctx.elapsed_s)
    return result


# ------------------------------------------------------------------ a custom antenna from a specification
@dataclass
class CustomRunResult:
    design: Any  # custom.build.CustomDesign
    spec_path: Path
    ctx: RunContext
    mode: str
    response: PortResponse | None = None
    tune: TuneResult | None = None
    files: list[Path] = field(default_factory=list)
    knobs: list[str] = field(default_factory=list)
    ranges: dict[str, tuple[float, float]] = field(default_factory=dict)
    peak_gain_dbi: float | None = None
    versions: dict[str, Any] = field(default_factory=dict)
    material_options: MaterialOptions = field(default_factory=MaterialOptions)

    def summary(self) -> dict[str, Any]:
        from antenna_studio.custom.units import UNIT_VAR

        spec, model = self.design.spec, self.design.model
        final = self.tune.values if self.tune is not None else {}
        f0 = spec.f0
        user_vars = [v for v in model.variables if v.name != UNIT_VAR]
        out: dict[str, Any] = {
            "kind": "custom",
            "mode": self.mode,
            "started": time.strftime("%Y-%m-%d %H:%M", time.localtime(self.ctx.started)),
            "label": spec.name,
            "f0_meaning": "design frequency",
            "command": " ".join(
                [f"antenna-studio {self.mode} {_quoted(str(self.spec_path))}", *material_flags(self.material_options)]
            ),
            "versions": self.versions,
            "spec_file": str(self.spec_path),
            "f0_ghz": f0,
            "band_ghz": list(spec.band) if spec.band else None,
            "targets": spec.targets.model_dump(),
            "materials": {k: m.model_dump() for k, m in spec.materials.items()},
            "material_options": options_summary(self.material_options),
            "variables": [
                {
                    "name": v.name,
                    "unit": v.unit,
                    "description": v.description or (f"= {v.expr}".replace(f" * {UNIT_VAR}", "") if v.expr else ""),
                    "start": v.value,
                    "final": model.values(**final)[v.name] if final else v.value,
                    "tuned": v.name in self.knobs,
                    "range": list(self.ranges[v.name]) if v.name in self.ranges else None,
                }
                for v in user_vars
            ],
            "plan": {
                "f_adapt_ghz": model.plan.f_adapt_ghz,
                "sweep_ghz": [model.plan.sweep_start_ghz, model.plan.sweep_stop_ghz],
                "sweep_points": model.plan.sweep_points,
                "sweep_type": model.plan.sweep_type,
                "max_passes": model.plan.max_passes,
                "max_delta_s": model.plan.max_delta_s,
                "wave_port": any(isinstance(pt, WavePort) for pt in model.ports),
            },
            "project": str(self.ctx.project_path),
            "elapsed_s": round(self.ctx.elapsed_s, 1),
            "start_values_mm": {v.name: v.value for v in user_vars},
            "notes": list(model.notes),
        }
        r = self.response
        if r is not None:
            bw = r.band(-10.0)
            out["result"] = {
                "f_res_ghz": round(r.f_res_ghz, 5),
                "s11_min_db": round(r.s11_min_db, 2),
                "s11_at_f0_db": round(r.s11_at(f0), 2),
                "band_10db_ghz": [round(bw[0], 5), round(bw[1], 5)] if bw else None,
                "zin_at_res_ohm": _complex(r.zin_at(r.f_res_ghz)),
                "zin_at_f0_ohm": _complex(r.zin_at(f0)),
                "peak_gain_dbi": None if self.peak_gain_dbi is None else round(self.peak_gain_dbi, 2),
            }
        t = self.tune
        if t is not None:
            out["tuning"] = {
                "tuner": "ProjectTuner",
                "knobs": self.knobs,
                "success": t.success,
                "message": t.message,
                "checks": [c.as_dict() for c in t.checks],
                "measured": {k: round(v, 4) for k, v in t.measured.items()},
                "solves": t.solves,
                "final_values_mm": {k: round(v, 4) for k, v in t.values.items()},
                "iterations": [
                    {
                        "values_mm": {k: round(v, 4) for k, v in it.values.items()},
                        "f_res_ghz": round(it.f_res_ghz, 5),
                        "s11_min_db": round(it.s11_min_db, 2),
                        "s11_at_f0_db": round(it.s11_f0_db, 2),
                        "zin_ohm": _complex(it.zin_ohm),
                        **({"metric": round(it.metric, 3)} if it.metric is not None else {}),
                    }
                    for it in t.iterations
                ],
            }
        out["files"] = [str(p) for p in self.files]
        return out


def _quoted(text: str) -> str:
    return f'"{text}"' if " " in text else text


def run_custom(
    spec_path: str | Path,
    settings: Settings,
    *,
    mode: str = "build",
    graphical: bool | None = None,
    cores: int | None = None,
    stop: StopCheck | None = None,
) -> CustomRunResult:
    """Build, solve or tune the antenna a JSON specification describes (docs/custom.md)."""
    import shutil

    from antenna_studio.custom.build import load
    from antenna_studio.solver.aedt import compat, discovery
    from antenna_studio.solver.aedt.backend import AedtSolver
    from antenna_studio.solver.aedt.render import render
    from antenna_studio.solver.aedt.reports import add_result_plots
    from antenna_studio.solver.aedt.session import AedtSession, SessionOptions

    if mode not in ("build", "solve", "tune"):
        raise ValueError(f"unknown mode {mode!r}")
    src = Path(spec_path).expanduser().resolve()
    design = load(src)
    design.model = model = custom_materials(design.model, settings.materials, design.spec.f0)
    tuner = design.tuner() if mode == "tune" else None

    backend = compat.require_backend()
    install = discovery.select_install(
        discovery.find_installs(explicit_root=settings.aedt.root), settings.aedt.version, settings.aedt.student
    )
    if backend.name == compat.OLDER:
        from antenna_studio.core.errors import NotAvailableYetError

        raise NotAvailableYetError("building models with the older PyAEDT API (AEDT 2022 R1) is not available yet")
    for w in check_disk_space(settings.projects.dir, settings.projects.min_free_gb):
        log.warning(w)
    non_graphical = settings.aedt.non_graphical if graphical is None else not graphical
    ctx = RunContext.named(settings.projects.dir, f"{model.name}_{design.spec.f0:g}GHz".replace(".", "p"))
    result = CustomRunResult(design, src, ctx, mode, material_options=settings.materials)
    result.versions = _versions(install, backend)
    if tuner is not None:
        result.knobs = list(tuner.knobs)
        result.ranges = knob_ranges(tuner, model.values())
    with ctx, working_dir(ctx.out_dir):
        shutil.copy2(src, ctx.out_dir / "spec.json")  # the run can be repeated, and reported, from its folder
        log.info(
            "run %s: %s (custom) at %g GHz, mode %s, AEDT %s",
            ctx.name,
            design.spec.name,
            design.spec.f0,
            mode,
            install.release,
        )
        for note in model.notes:
            log.warning("specification: %s", note)
        with AedtSession(install, SessionOptions(non_graphical=non_graphical), backend=backend) as session:
            hfss = session.open(ctx.project_path, "antenna")
            render(hfss, model)
            session.save()
            if mode != "build":
                solver = _stoppable(AedtSolver(hfss, model, cores=cores, batch_log=ctx.out_dir / "batch.log"), stop)
                if tuner is not None:
                    start = {k: model.variable(k).value for k in tuner.knobs}
                    result.tune = tuner.run(solver, start)
                    result.tune.checks = tuner.checks(result.tune)
                    result.response = result.tune.response
                    log.info("tuning: %s", result.tune.message)
                else:
                    result.response = solver.solve()
                try:
                    result.peak_gain_dbi = solver.peak_gain_db()
                except Exception as e:  # the gain is a report figure, never a reason to fail the run
                    log.warning("could not read the peak gain: %s", e)
            add_result_plots(hfss, model, tuner.knobs if tuner is not None and mode != "build" else ())
            session.save()
        if result.response is not None:
            title = f"{design.spec.name}, {design.spec.f0:g} GHz" + (" (tuned)" if result.tune else "")
            result.files.append(save_s11_plot(result.response, design.spec.f0, ctx.out_dir / "s11.png", title))
            result.files.append(save_response_csv(result.response, ctx.out_dir / "s11.csv"))
        summary_path = ctx.out_dir / "result.json"
        result.files.append(summary_path)
        summary = result.summary()  # one summary, so result.json and the report agree
        summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        if result.response is not None:
            _write_report(ctx.out_dir, result.files)
            summary["files"] = [str(f) for f in result.files]
            summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        log.info("run finished in %.0f s", ctx.elapsed_s)
    return result


# ------------------------------------------------------------------ a user's own project
PROJECT_SWEEP = "StudioSweep"


@dataclass(frozen=True)
class ProjectRequest:
    """``antenna-studio tune-project``: what to tune in an existing .aedt project."""

    path: Path
    f0_ghz: float
    variables: tuple[TunedVarSpec, ...]
    design: str | None = None
    setup: str | None = None
    port: str | None = None
    band_ghz: tuple[float, float] | None = None
    target_db: float = -10.0
    max_solves: int = 20
    keep_adaptive: bool = False  # keep the setup's own adaptive frequency instead of f0


@dataclass(frozen=True)
class TunedVarSpec:
    name: str
    frequency: bool = False
    lo: float | None = None  # in the variable's own unit; default -30% / +30% of the start value
    hi: float | None = None


@dataclass
class ProjectRunResult:
    request: ProjectRequest
    ctx: RunContext
    design: str = ""
    setup: str = ""
    port: str = ""
    units: dict[str, str] = field(default_factory=dict)
    start: dict[str, float] = field(default_factory=dict)
    response: PortResponse | None = None
    tune: TuneResult | None = None
    files: list[Path] = field(default_factory=list)
    roles: dict[str, str] = field(default_factory=dict)  # variable -> "frequency" or "shape"
    ranges: dict[str, tuple[float, float]] = field(default_factory=dict)
    versions: dict[str, Any] = field(default_factory=dict)
    command: str = ""

    def summary(self) -> dict[str, Any]:
        q = self.request
        final = self.tune.values if self.tune is not None else {}
        out: dict[str, Any] = {
            "kind": "project",
            "mode": "tune-project",
            "started": time.strftime("%Y-%m-%d %H:%M", time.localtime(self.ctx.started)),
            "label": Path(q.path).stem,
            "command": self.command,
            "versions": self.versions,
            "variables": [
                {
                    "name": k,
                    "unit": self.units.get(k, ""),
                    "description": f"{self.roles.get(k, 'shape')} variable, tuned within {lo:.4g}–{hi:.4g}",
                    "start": v,
                    "final": final.get(k, v),
                    "tuned": True,
                    "range": [lo, hi],
                }
                for k, v in self.start.items()
                for lo, hi in [self.ranges.get(k, (v, v))]
            ],
            "source": str(q.path),
            "project": str(self.ctx.project_path),
            "design": self.design,
            "setup": self.setup,
            "port": self.port,
            "f0_ghz": q.f0_ghz,
            "band_ghz": list(q.band_ghz) if q.band_ghz else None,
            "target_db": q.target_db,
            "elapsed_s": round(self.ctx.elapsed_s, 1),
            "start_values": {k: f"{v:g}{self.units.get(k, '')}" for k, v in self.start.items()},
        }
        r = self.response
        if r is not None:
            bw = r.band(q.target_db)
            out["result"] = {
                "f_res_ghz": round(r.f_res_ghz, 5),
                "s11_min_db": round(r.s11_min_db, 2),
                "s11_at_f0_db": round(r.s11_at(q.f0_ghz), 2),
                "band_10db_ghz": [round(bw[0], 5), round(bw[1], 5)] if bw else None,
                "zin_at_res_ohm": _complex(r.zin_at(r.f_res_ghz)),
                "zin_at_f0_ohm": _complex(r.zin_at(q.f0_ghz)),
                "peak_gain_dbi": None,
            }
        t = self.tune
        if t is not None:
            out["tuning"] = {
                "tuner": "ProjectTuner",
                "knobs": list(self.start),
                "success": t.success,
                "message": t.message,
                "checks": [c.as_dict() for c in t.checks],
                "measured": {},
                "solves": t.solves,
                "final_values": {k: f"{v:.6g}{self.units.get(k, '')}" for k, v in t.values.items()},
                "iterations": [
                    {
                        "values": {k: round(v, 5) for k, v in it.values.items()},
                        "objective": it.metric,
                        "f_res_ghz": round(it.f_res_ghz, 5),
                        "s11_at_f0_db": round(it.s11_f0_db, 2),
                    }
                    for it in t.iterations
                ],
            }
        out["files"] = [str(p) for p in self.files]
        return out


def _project_ranges(q: ProjectRequest, start: dict[str, float]) -> tuple[TunedVar, ...]:
    out = []
    for v in q.variables:
        x = start[v.name]
        lo = v.lo if v.lo is not None else x - 0.3 * abs(x)
        hi = v.hi if v.hi is not None else x + 0.3 * abs(x)
        lo, hi = min(lo, hi, x), max(lo, hi, x)
        out.append(TunedVar(v.name, lo, hi, v.frequency))
    return tuple(out)


def _prepare_setup(hfss: Any, q: ProjectRequest) -> str:
    """Pick the setup, aim its adaptive frequency, turn off its own sweeps and add ours."""
    setups = [str(n) for n in (getattr(hfss, "setup_names", None) or [])]
    if q.setup is not None and q.setup not in setups:
        raise SolverError(f"design has no setup {q.setup!r}; it has {', '.join(setups) or 'none'}")
    f_adapt = q.band_ghz[1] if q.band_ghz else q.f0_ghz
    if not setups:
        log.info("the design has no solution setup: adding Setup1 at %g GHz", f_adapt)
        st = hfss.create_setup("Setup1")
        st.props["Frequency"] = f"{f_adapt:g}GHz"
        st.props["MaximumPasses"] = 10
        st.props["MaxDeltaS"] = 0.02
        st.update()
        setups = ["Setup1"]
    name = q.setup or setups[0]
    setup = next((s for s in (getattr(hfss, "setups", None) or []) if getattr(s, "name", None) == name), None)
    existing: set[str] = set()
    if setup is not None:
        if not q.keep_adaptive:
            setup.props["Frequency"] = f"{f_adapt:g}GHz"
            setup.update()
            log.info("adaptive frequency of %s set to %g GHz", name, f_adapt)
        for sw in list(getattr(setup, "sweeps", None) or []):
            existing.add(str(getattr(sw, "name", "")))
            key = "Enabled" if "Enabled" in sw.props else "IsEnabled"
            if sw.props.get(key, True):
                sw.props[key] = False
                sw.update()
                log.info("disabled the project's sweep %s in the copy (saves solve time)", sw.name)
    if q.band_ghz:
        start, stop = 0.85 * q.band_ghz[0], 1.15 * q.band_ghz[1]
    else:
        start, stop = 0.8 * q.f0_ghz, 1.2 * q.f0_ghz
    sweep = PROJECT_SWEEP
    k = 2
    while sweep in existing:
        sweep, k = f"{PROJECT_SWEEP}{k}", k + 1
    ok = hfss.create_linear_count_sweep(
        name, "GHz", start, stop, 201, name=sweep, save_fields=False, sweep_type="Interpolating"
    )
    if not ok:
        raise SolverError(f"could not add the frequency sweep to setup {name}")
    log.info("sweep %s: %.4g-%.4g GHz, 201 points (interpolating)", sweep, start, stop)
    return f"{name}\n{sweep}"


def run_project(
    q: ProjectRequest,
    settings: Settings,
    *,
    graphical: bool | None = None,
    cores: int | None = None,
    stop: StopCheck | None = None,
) -> ProjectRunResult:
    """Tune variables of an existing HFSS design. Works on a copy in a new run folder; the original
    project is never opened or changed."""
    import shutil

    from antenna_studio.core.aedt_file import read_project, split_value
    from antenna_studio.core.errors import DesignInputError
    from antenna_studio.solver.aedt import compat, discovery
    from antenna_studio.solver.aedt.backend import ProjectSolver
    from antenna_studio.solver.aedt.session import AedtSession, SessionOptions
    from antenna_studio.tuning.project import ProjectTuner

    src = Path(q.path).expanduser().resolve()
    if src.suffix.lower() != ".aedt" or not src.is_file():
        raise DesignInputError(f"not an HFSS project file (.aedt): {src}")
    if src.with_name(src.name + ".lock").exists():
        log.warning("%s looks open in AEDT (a .lock file exists); the copy is taken from the last save", src.name)
    if not q.variables:
        raise DesignInputError("choose at least one variable to tune (--var name)")
    if q.band_ghz and not q.band_ghz[0] < q.band_ghz[1]:
        raise DesignInputError("the band must be given low first: --band 2.4:2.5")
    info = read_project(src)
    d = info.design(q.design)
    if d is None:
        names = ", ".join(x.name for x in info.designs) or "none"
        raise DesignInputError(f"project has no design {q.design!r}; its designs: {names}")
    units: dict[str, str] = {}
    start: dict[str, float] = {}
    for v in q.variables:
        raw = d.variables.get(v.name, info.variables.get(v.name))
        if raw is None:
            raise DesignInputError(f"design {d.name} has no variable {v.name!r}; it has {', '.join(d.variables)}")
        sv = split_value(raw)
        if sv is None:
            raise DesignInputError(f"{v.name} = {raw!r} is an expression; only plain values can be tuned")
        start[v.name], units[v.name] = sv
    ranges = _project_ranges(q, start)
    tuner = ProjectTuner(q.f0_ghz, ranges, band=q.band_ghz, target_db=q.target_db, max_iter=q.max_solves)

    backend = compat.require_backend()
    install = discovery.select_install(
        discovery.find_installs(explicit_root=settings.aedt.root), settings.aedt.version, settings.aedt.student
    )
    if backend.name == compat.OLDER:
        from antenna_studio.core.errors import NotAvailableYetError

        raise NotAvailableYetError("tuning projects with the older PyAEDT API (AEDT 2022 R1) is not available yet")
    for w in check_disk_space(settings.projects.dir, settings.projects.min_free_gb):
        log.warning(w)
    non_graphical = settings.aedt.non_graphical if graphical is None else not graphical
    ctx = RunContext.named(settings.projects.dir, f"{src.stem}_tuned")
    result = ProjectRunResult(q, ctx, design=d.name, units=units, start=dict(start))
    result.roles = {t.name: "frequency" if t.frequency else "shape" for t in ranges}
    result.ranges = {t.name: (t.lo, t.hi) for t in ranges}
    result.versions = _versions(install, backend)
    result.command = project_command_line(q)
    with ctx, working_dir(ctx.out_dir):
        shutil.copy2(src, ctx.project_path)
        log.info("run %s: tuning %s (design %s) on a copy; the original is not changed", ctx.name, src, d.name)
        log.info(
            "tuned variables: %s",
            ", ".join(
                f"{t.name} = {start[t.name]:g}{units[t.name]} ({'frequency' if t.frequency else 'shape'}, "
                f"{t.lo:g}-{t.hi:g})"
                for t in ranges
            ),
        )
        options = SessionOptions(non_graphical=non_graphical, solution_type=None)
        with AedtSession(install, options, backend=backend) as session:
            hfss = session.open(ctx.project_path, d.name)
            setup, sweep = _prepare_setup(hfss, q).split("\n")
            session.save()
            solver = ProjectSolver(
                hfss, setup, sweep, q.port or "", units, cores=cores, batch_log=ctx.out_dir / "batch.log"
            )
            result.setup = setup
            result.tune = tuner.run(_stoppable(solver, stop), start)
            result.tune.checks = tuner.checks(result.tune)
            result.response = result.tune.response
            result.port = solver.port
            log.info("tuning: %s", result.tune.message)
            session.save()
        r = result.response
        if r is not None:
            title = f"{src.stem} ({d.name}), {q.f0_ghz:g} GHz (tuned)"
            result.files.append(save_s11_plot(r, q.f0_ghz, ctx.out_dir / "s11.png", title))
            result.files.append(save_response_csv(r, ctx.out_dir / "s11.csv"))
        result.files.append(ctx.project_path)
        summary_path = ctx.out_dir / "result.json"
        result.files.append(summary_path)
        summary = result.summary()  # one summary, so result.json and the report agree
        summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        if r is not None:
            _write_report(ctx.out_dir, result.files)
            summary["files"] = [str(f) for f in result.files]
            summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        log.info("run finished in %.0f s", ctx.elapsed_s)
    return result
