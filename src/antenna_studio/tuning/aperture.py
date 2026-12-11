"""Tuners for the horn and the axial-mode helix.

- ``HornTuner``: the flare is re-synthesized for a design gain until the simulated peak gain is
  within ``gain_tol`` of the target (HFSS gain runs a little below the closed-form estimate), then
  the flare length is searched for the match (S11 at f0).
- ``HelixTuner``: the matching strip's width is searched for the match (S11 at f0), then the
  pitch for the boresight axial ratio at f0, and the size only if both still miss.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import numpy as np

from antenna_studio.core.results import PortResponse
from antenna_studio.solver.base import Solver
from antenna_studio.tuning.checks import Check, at_most, num
from antenna_studio.tuning.polarisation import axial_ratio_db
from antenna_studio.tuning.resonance import Iteration, TuneResult

log = logging.getLogger(__name__)


@dataclass
class HornTuner:
    f0_ghz: float
    gain_db: float  # target peak gain (dBi)
    flare: Callable[[float], tuple[float, float, float]]  # design gain -> (a1, b1, L) in mm
    gain_tol: float = 0.5
    target_db: float = -15.0
    max_iter: int = 8
    vars: tuple[str, str, str] = ("hn_a1", "hn_b1", "hn_L")

    @property
    def knobs(self) -> list[str]:
        return list(self.vars)

    def checks(self, result: TuneResult) -> list[Check]:
        if not result.iterations:
            return []
        it, f0, gt = result.iterations[-1], self.f0_ghz, self.gain_db
        g = it.metric
        gain = (
            Check("Peak gain", f"{gt:g} ± {self.gain_tol:g} dBi", "not measured", None)
            if g is None
            else Check("Peak gain", f"{gt:g} ± {self.gain_tol:g} dBi", f"{num(g)} dBi", abs(g - gt) <= self.gain_tol)
        )
        return [gain, at_most(f"S11 at {f0:g} GHz", it.s11_f0_db, self.target_db)]

    def run(self, solver: Solver, start: Mapping[str, float]) -> TuneResult:
        f0, gt = self.f0_ghz, self.gain_db
        values = dict(start)
        iterations: list[Iteration] = []
        gd, lk = gt, 1.0  # design gain fed to the synthesis, flare length factor
        lk_step, lk_dir = 0.15, 1.0
        best_lk: tuple[float, float] | None = None  # (factor, S11)
        scored: list[tuple[float, dict[str, float], PortResponse]] = []
        message = f"targets not met in {self.max_iter} solves"

        def apply() -> None:
            a1, b1, length = self.flare(gd)
            values.update(dict(zip(self.vars, (a1, b1, lk * length), strict=True)))
            solver.set_variables(values)

        apply()
        for i in range(1, self.max_iter + 1):
            r = solver.solve()
            s11 = r.s11_at(f0)
            read = getattr(solver, "peak_gain_db", None)
            g = read() if read else None
            k = r.dip_near(f0)
            iterations.append(Iteration(i, dict(values), r.dip_freq(k), float(r.s11_db[k]), r.zin_at(f0), f0, s11,
                                        metric=g))  # fmt: skip
            log.info("solve %d: design gain %.2f dBi, flare length x%.3f -> peak gain %s, S11 at f0 %.2f dB",
                     i, gd, lk, "unreadable" if g is None else f"{g:.2f} dBi", s11)  # fmt: skip
            if g is None:
                message = "the peak gain could not be read"
                break
            scored.append((abs(g - gt) / self.gain_tol + max(0.0, s11 - self.target_db) / 2, dict(values), r))
            gain_ok = abs(g - gt) <= self.gain_tol
            if gain_ok and s11 <= self.target_db:
                msg = f"targets met after {i} solve(s): peak gain {g:.2f} dBi, S11 at f0 {s11:.1f} dB"
                return TuneResult(True, values, r, iterations, msg)
            if not gain_ok:
                gd = min(max(gd + (gt - g), 8.0), 30.0)
                best_lk, lk_step, lk_dir = None, 0.15, 1.0  # earlier S11 values no longer apply
                apply()
                continue
            if best_lk is None or s11 < best_lk[1]:
                best_lk = (lk, s11)
            else:
                lk_dir, lk_step = -lk_dir, lk_step / 2
            if lk_step < 0.03:
                message = "the flare-length search converged without reaching the match"
                break
            lk = min(max(best_lk[0] * (1 + lk_dir * lk_step), 0.7), 2.0)
            apply()
        if not scored:
            return TuneResult(False, values, r, iterations, message)
        _, vals, r = min(scored, key=lambda e: e[0])
        if vals != values:
            log.info("restoring the best settings and solving once more")
            values = vals
            solver.set_variables(values)
            r = solver.solve()
            k = r.dip_near(f0)
            iterations.append(Iteration(len(iterations) + 1, dict(values), r.dip_freq(k), float(r.s11_db[k]),
                                        r.zin_at(f0), f0, r.s11_at(f0)))  # fmt: skip
        return TuneResult(False, values, r, iterations, message)


@dataclass
class HelixTuner:
    """An axial-mode helix is broadband: its S11 is a wide band with shallow ripples, so the
    deepest dip says little about where it works. The targets are read at f0 itself: the match
    (S11) and the boresight axial ratio. The size starts at C = λ (Kraus) and moves only within
    ``scale_range`` when that lowers the miss; the matching strip's width sets the match and the
    pitch the axial ratio."""

    f0_ghz: float
    scale_var: str = "hx_s"
    match_var: str = "mt_w"
    pitch_var: str = "hx_p"
    target_db: float = -10.0  # S11 at f0
    ar_db: float = 3.0  # boresight axial ratio at f0
    scale_range: tuple[float, float] = (0.85, 1.15)  # about 0.85 λ to 1.15 λ circumference
    match_range: tuple[float, float] = (1.0, 20.0)  # mm
    pitch_range: tuple[float, float] = (0.7, 1.5)
    max_iter: int = 14

    @property
    def knobs(self) -> list[str]:
        return [self.scale_var, self.match_var, self.pitch_var]

    def checks(self, result: TuneResult) -> list[Check]:
        if not result.iterations:
            return []
        it, f0 = result.iterations[-1], self.f0_ghz
        return [
            at_most(f"S11 at {f0:g} GHz", result.response.s11_at(f0), self.target_db),
            at_most(f"Axial ratio at {f0:g} GHz (boresight)", it.axial_ratio_db, self.ar_db),
        ]

    def run(self, solver: Solver, start: Mapping[str, float]) -> TuneResult:
        f0 = self.f0_ghz
        values = dict(start)
        solver.set_variables(values)
        iterations: list[Iteration] = []
        seen: list[tuple[float, dict[str, float], PortResponse, bool]] = []

        def cost_of(s: float, a: float) -> float:
            a = 10.0 if np.isnan(a) else a
            return max(0.0, s - self.target_db) / 2 + 2 * max(0.0, a - self.ar_db) / self.ar_db

        def evaluate(tag: str) -> tuple[float, float, PortResponse]:
            r = solver.solve()
            k = r.dip_near(f0)
            f_min = r.dip_freq(k)
            s0 = r.s11_at(f0)
            read = getattr(solver, "boresight_sweep", None)
            sweep = read() if read else None
            ar = float("nan")
            if sweep is not None:
                fa, ex, ey = sweep
                ar = float(np.interp(f0, fa, axial_ratio_db(ex, ey)))
            iterations.append(Iteration(len(iterations) + 1, dict(values), f_min, float(r.s11_db[k]), r.zin_at(f_min),
                                        f_min, s0, axial_ratio_db=None if np.isnan(ar) else ar))  # fmt: skip
            ok = s0 <= self.target_db and ar <= self.ar_db
            seen.append((cost_of(s0, ar), dict(values), r, ok))
            log.info(
                "solve %d (%s): %s -> S11 at f0 %.2f dB (deepest %.2f dB at %.3f GHz), boresight AR %s",
                len(iterations), tag, ", ".join(f"{k_}={v:.3f}" for k_, v in values.items()), s0,
                float(r.s11_db[k]), f_min, "unreadable" if np.isnan(ar) else f"{ar:.2f} dB",
            )  # fmt: skip
            return s0, ar, r

        def setv(name: str, v: float) -> None:
            values[name] = v
            solver.set_variables({name: v})

        def budget() -> bool:
            return len(iterations) < self.max_iter

        s0, ar, r = evaluate("start")

        def search(var: str, lo: float, hi: float, step: float, score: Callable[[], float], done: Callable[[], bool],
                   tag: str) -> None:  # fmt: skip
            nonlocal s0, ar, r
            best, direction, fails = score(), 1.0, 0
            while not done() and budget() and step > 0.02 and fails < 4:
                base = values[var]
                new = min(max(base * (1 + direction * step), lo), hi)
                if abs(new - base) < 1e-4:
                    direction, fails = -direction, fails + 1
                    continue
                setv(var, new)
                s0, ar, r = evaluate(tag)
                if score() < best - 0.1:
                    best, fails = score(), 0
                else:
                    setv(var, base)
                    direction, fails = -direction, fails + 1
                    if fails % 2 == 0:
                        step /= 2

        def met() -> bool:
            return s0 <= self.target_db and ar <= self.ar_db

        def arv() -> float:
            return 10.0 if np.isnan(ar) else ar

        # 1. strip width for the match, 2. pitch for the axial ratio (keeping the match),
        # 3. size, only if both are still missed
        search(self.match_var, *self.match_range, 0.3, lambda: s0, lambda: s0 <= self.target_db, "strip")
        search(self.pitch_var, *self.pitch_range, 0.1, lambda: arv() + max(0.0, s0 - self.target_db), met, "pitch")
        s_lo, s_hi = (start[self.scale_var] * k for k in self.scale_range)
        search(self.scale_var, s_lo, s_hi, 0.05, lambda: cost_of(s0, ar), met, "size")
        _, vals, r, ok = min(seen, key=lambda e: (not e[3], e[0]))
        if vals != values:
            log.info("restoring the best settings and solving once more")
            solver.set_variables(vals)
            values = vals
            s0, ar, r = evaluate("best")
            ok = seen[-1][3]
        ar_txt = "unreadable" if np.isnan(ar) else f"{ar:.2f} dB"
        msg = (f"{'targets met' if ok else 'targets not met'} after {len(iterations)} solve(s): S11 at f0 "
               f"{s0:.1f} dB, boresight AR at f0 {ar_txt}")  # fmt: skip
        return TuneResult(ok, values, r, iterations, msg)
