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
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest
from antenna_studio.core.results import PortResponse
from antenna_studio.tuning.project import TunedVar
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

    def summary(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "antenna": self.request.antenna,
            "f0_ghz": self.request.f0_ghz,
            "substrate": self.request.substrate.model_dump() if self.request.substrate else None,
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
            }
        t = self.tune
        if t is not None:
            out["tuning"] = {
                "success": t.success,
                "message": t.message,
                "solves": t.solves,
                "final_values_mm": {k: round(v, 4) for k, v in t.values.items()},
                "iterations": [
                    {
                        "values_mm": {k: round(v, 4) for k, v in it.values.items()},
                        "f_res_ghz": round(it.f_res_ghz, 5),
                        "s11_min_db": round(it.s11_min_db, 2),
                        "zin_ohm": _complex(it.zin_ohm),
                        **({"metric": round(it.metric, 3)} if it.metric is not None else {}),
                        **({"axial_ratio_db": round(it.axial_ratio_db, 2)} if it.axial_ratio_db is not None else {}),
                    }
                    for it in t.iterations
                ],
            }
        out["files"] = [str(p) for p in self.files]
        return out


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
    result = RunResult(request, model, ctx, check)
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
                    result.response = result.tune.response
                    log.info("tuning: %s", result.tune.message)
                else:
                    result.response = solver.solve()
        if result.response is not None:
            title = f"{antenna.label}, {request.f0_ghz:g} GHz" + (" (tuned)" if result.tune else "")
            result.files.append(save_s11_plot(result.response, request.f0_ghz, ctx.out_dir / "s11.png", title))
        summary_path = ctx.out_dir / "result.json"
        result.files.append(summary_path)
        summary_path.write_text(json.dumps(result.summary(), indent=2), encoding="utf-8")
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

    def summary(self) -> dict[str, Any]:
        q = self.request
        out: dict[str, Any] = {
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
            }
        t = self.tune
        if t is not None:
            out["tuning"] = {
                "success": t.success,
                "message": t.message,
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
            result.response = result.tune.response
            result.port = solver.port
            log.info("tuning: %s", result.tune.message)
            session.save()
        r = result.response
        if r is not None:
            title = f"{src.stem} ({d.name}), {q.f0_ghz:g} GHz (tuned)"
            result.files.append(save_s11_plot(r, q.f0_ghz, ctx.out_dir / "s11.png", title))
        result.files.append(ctx.project_path)
        summary_path = ctx.out_dir / "result.json"
        result.files.append(summary_path)
        summary_path.write_text(json.dumps(result.summary(), indent=2), encoding="utf-8")
        log.info("run finished in %.0f s", ctx.elapsed_s)
    return result
