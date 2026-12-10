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
        self.setup, self.sweep = SETUP, SWEEP
        self.port = model.ports[0].name

    @property
    def _s11(self) -> str:
        return f"dB(S({self.port},{self.port}))"

    @property
    def _zre(self) -> str:
        return f"re(Z({self.port},{self.port}))"

    @property
    def _zim(self) -> str:
        return f"im(Z({self.port},{self.port}))"

    def unit(self, name: str) -> str:
        return self.model.variable(name).unit

    def set_variables(self, values: Mapping[str, float]) -> None:
        for name, value in values.items():
            self.hfss[name] = f"{value:.12g}{self.unit(name)}"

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
        ok = self.hfss.analyze_setup(self.setup, cores=self.cores)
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
            expressions=[self._s11, self._zre, self._zim], setup_sweep_name=f"{self.setup} : {self.sweep}"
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
                setup_sweep_name=f"{self.setup} : LastAdaptive",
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
        data = self.hfss.post.get_solution_data(expressions=[expr], setup_sweep_name=f"{self.setup} : {self.sweep}")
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
                    setup_sweep_name=f"{self.setup} : {self.sweep}",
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


class ProjectSolver(AedtSolver):
    """Solves a design from a user's own project: its setup, our sweep, the chosen port, and the
    units each tuned variable had in the project."""

    def __init__(
        self,
        hfss: Any,
        setup: str,
        sweep: str,
        port: str,
        units: Mapping[str, str],
        cores: int | None = None,
        batch_log: Path | None = None,
    ) -> None:
        self.hfss = hfss
        self.cores = cores
        self.batch_log = batch_log
        self.solves = 0
        self.setup, self.sweep, self.port = setup, sweep, port
        self.units = dict(units)
        self._port_found = False

    def port_candidates(self) -> list[str]:
        """The requested port first, then the design's excitations (``P1`` and ``P1:1``), then common names."""
        out = [self.port] if self.port else []
        try:
            excitations = [str(e) for e in (self.hfss.excitations or [])]
        except Exception:  # an older or partial design: fall back to the common names
            excitations = []
        for e in excitations:
            for c in (e, e.split(":")[0], f"{e}:1"):
                if c not in out:
                    out.append(c)
        for c in ("1", "Port1", "1:1", "Port1:1"):
            if c not in out:
                out.append(c)
        return out

    def read(self) -> PortResponse | None:
        if self._port_found:
            return super().read()
        for c in self.port_candidates():
            self.port = c
            try:
                r = super().read()
            except Exception:  # PyAEDT raises when the expression names no excitation
                r = None
            if r is not None and len(r.f_ghz) > 2:
                self._port_found = True
                log.info("reading S11 of port %s from %s : %s", c, self.setup, self.sweep)
                return r
        raise SolverError(
            "could not read S11 from the project after solving. Check that the design has a port and pass "
            "its name with --port (as it appears in HFSS, for example 1 or Port1)."
        )

    def unit(self, name: str) -> str:
        return self.units.get(name, "")

    def peak_gain_db(self) -> float | None:
        return None  # the project's far-field setup is its own; gain is not a tune-project target

    def coupling_db(self) -> None:
        return None

    def boresight_sweep(self) -> None:
        return None
