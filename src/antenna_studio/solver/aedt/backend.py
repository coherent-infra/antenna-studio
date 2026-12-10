"""HFSS implementation of :class:`antenna_studio.solver.base.Solver`."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

from antenna_studio.core.errors import SolverError
from antenna_studio.core.geometry import Model
from antenna_studio.core.results import PortResponse, to_ghz_array
from antenna_studio.solver.aedt.render import SETUP, SPHERE, SWEEP

log = logging.getLogger(__name__)

_LOCK_HINT = (
    "Open the HFSS Message Manager for details. If it mentions locked files (.asol_priv, .lock) or "
    "'Error updating solution state', close every AEDT window, end ansysedt processes, and run again."
)


class AedtSolver:
    """Solves an already-drawn model and reads the first port's S11 and input impedance."""

    def __init__(self, hfss: Any, model: Model, cores: int | None = None, batch_log: Path | None = None) -> None:
        self.hfss = hfss
        self.model = model
        self.cores = cores
        self.batch_log = batch_log  # AEDT's batch.log; its [error] lines explain a failed solve
        self.solves = 0
        port = model.ports[0].name
        self._s11 = f"dB(S({port},{port}))"
        self._zre = f"re(Z({port},{port}))"
        self._zim = f"im(Z({port},{port}))"

    def set_variables(self, values: Mapping[str, float]) -> None:
        for name, value in values.items():
            self.hfss[name] = f"{value:.12g}{self.model.variable(name).unit}"

    def _log_size(self) -> int:
        try:
            return self.batch_log.stat().st_size if self.batch_log else 0
        except OSError:
            return 0

    def _new_errors(self, offset: int) -> list[str]:
        """``[error]`` lines AEDT wrote to batch.log since ``offset``."""
        if self.batch_log is None:
            return []
        try:
            with self.batch_log.open("r", encoding="utf-8", errors="replace") as f:
                f.seek(offset)
                text = f.read()
        except OSError:
            return []
        return [ln.strip() for ln in text.splitlines() if "[error]" in ln]

    def _analyze(self) -> None:
        self.solves += 1
        offset = self._log_size()
        ok = self.hfss.analyze_setup(SETUP, cores=self.cores)
        if ok is False:
            errors = self._new_errors(offset)
            detail = "".join(f"\n  AEDT: {e}" for e in errors)
            if any("limit for simulation" in e and "Student" in e for e in errors):
                detail += (
                    "\nThis model needs more mesh elements than the Ansys Student licence allows. "
                    "Use a full licence, or a smaller variant of the antenna."
                )
            raise SolverError(f"HFSS reported an error while solving.{detail}\n{_LOCK_HINT}")

    def read(self) -> PortResponse | None:
        """Read the last solution, or None if HFSS has none (for example after an engine restart)."""
        data = self.hfss.post.get_solution_data(
            expressions=[self._s11, self._zre, self._zim], setup_sweep_name=f"{SETUP} : {SWEEP}"
        )
        if not data:
            return None
        f, s11 = data.get_expression_data(self._s11)
        _, zre = data.get_expression_data(self._zre)
        _, zim = data.get_expression_data(self._zim)
        unit = (getattr(data, "units_sweeps", None) or {}).get(data.primary_sweep) or "GHz"
        f_ghz = to_ghz_array(f, unit)
        return PortResponse(f_ghz, np.asarray(s11, dtype=float), np.asarray(zre) + 1j * np.asarray(zim))

    def peak_gain_db(self) -> float | None:
        """Peak total gain (dBi) over the far-field sphere at the adaptive frequency.

        Read from the last adaptive pass, so it is only available when the model asks for far fields.
        """
        if not self.model.plan.far_field:
            return None
        f = f"{self.model.plan.f_adapt_ghz:.12g}GHz"
        expr = "dB(GainTotal)"
        try:
            data = self.hfss.post.get_solution_data(
                expressions=[expr],
                setup_sweep_name=f"{SETUP} : LastAdaptive",
                report_category="Far Fields",
                context=SPHERE,
                primary_sweep_variable="Theta",
                variations={"Freq": [f], "Theta": ["All"], "Phi": ["All"]},
            )
            if not data:
                return None
            _, g = data.get_expression_data(expr, sweeps=["Theta", "Phi"])
            g = np.asarray(g, dtype=float)
            g = g[np.isfinite(g)]
        except Exception as e:  # a far-field read must never end a tuning run
            log.warning("could not read the peak gain: %s", e)
            return None
        return float(g.max()) if g.size else None

    def coupling_db(self) -> tuple[np.ndarray, np.ndarray] | None:
        """|S21| in dB over the sweep (port 2 to port 1), or None for a one-port model."""
        if len(self.model.ports) < 2:
            return None
        a, b = self.model.ports[1].name, self.model.ports[0].name
        expr = f"dB(S({a},{b}))"
        data = self.hfss.post.get_solution_data(expressions=[expr], setup_sweep_name=f"{SETUP} : {SWEEP}")
        if not data:
            return None
        f, s21 = data.get_expression_data(expr)
        unit = (getattr(data, "units_sweeps", None) or {}).get(data.primary_sweep) or "GHz"
        return to_ghz_array(f, unit), np.asarray(s21, dtype=float)

    def boresight_sweep(self) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
        """Far field along +z (theta = 0) over the frequency sweep: (f_ghz, E_x, E_y), complex.

        Needs a sweep that keeps fields (``SolvePlan.sweep_fields``). At theta = 0, phi = 0 the
        theta unit vector is x and the phi unit vector is y. Only the ratio of the two components
        matters (polarisation), so their common scale and phase are irrelevant.
        """
        plan = self.model.plan
        if not (plan.far_field and plan.sweep_fields):
            return None
        comps: list[np.ndarray] = []
        f_ghz: np.ndarray | None = None
        try:
            for comp in ("rETheta", "rEPhi"):
                data = self.hfss.post.get_solution_data(
                    expressions=[comp],
                    setup_sweep_name=f"{SETUP} : {SWEEP}",
                    report_category="Far Fields",
                    context=SPHERE,
                    primary_sweep_variable="Freq",
                    variations={"Freq": ["All"], "Theta": ["0deg"], "Phi": ["0deg"]},
                )
                if not data:
                    return None
                f, re = data.get_expression_data(comp, formula="real")
                _, im = data.get_expression_data(comp, formula="imag")
                unit = (getattr(data, "units_sweeps", None) or {}).get("Freq") or "GHz"
                f_ghz = to_ghz_array(f, unit)
                comps.append(np.asarray(re, dtype=float) + 1j * np.asarray(im, dtype=float))
        except Exception as e:  # a far-field read must never end a tuning run
            log.warning("could not read the boresight field over the sweep: %s", e)
            return None
        assert f_ghz is not None
        ex, ey = comps
        ok = np.isfinite(f_ghz) & np.isfinite(ex) & np.isfinite(ey)
        if ok.sum() < 3 or ex.shape != ey.shape:
            return None
        order = np.argsort(f_ghz[ok])
        return f_ghz[ok][order], ex[ok][order], ey[ok][order]

    def solve(self) -> PortResponse:
        self._analyze()
        resp = self.read()
        if resp is None:
            log.warning("HFSS returned no data after solving (the engine may have restarted); solving once more")
            self._analyze()
            resp = self.read()
        if resp is None:
            raise SolverError(f"HFSS solved but returned no S11 data. {_LOCK_HINT}")
        self.hfss.save_project()  # a crash later must not lose this solution
        return resp
