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
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from antenna_studio import registry, verification
from antenna_studio.config.settings import Settings
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest
from antenna_studio.core.results import PortResponse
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
        stamp = time.strftime("%Y%m%d_%H%M%S")
        name = f"{request.antenna}_{request.f0_ghz:g}GHz_{stamp}".replace(".", "p")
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
                solver = AedtSolver(hfss, model, cores=cores, batch_log=ctx.out_dir / "batch.log")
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
