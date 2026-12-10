"""Tuning a user's own HFSS design (``antenna-studio tune-project``).

The user picks the variables. *Frequency* variables are the dimensions whose size sets the
resonance (a resonant length, or a whole-antenna scale): they are scaled together by
f_measured / f_target, since frequency goes as 1/size. *Shape* variables (feed position, inset,
gap, stub...) are then searched one at a time, a relative step up and down, keeping a move only
if it lowers the objective; all steps halve when a full round finds nothing better.

Narrowband (no band given): the target is the S11 dip nearest f0 within ``freq_tol`` of f0 and
S11 at f0 at most ``target_db``. Band [lo, hi]: the lower edge where S11 falls below
``target_db`` is steered onto lo, and the objective is the mean dB by which S11 rises above the
target over the band (plus a quarter of the worst); success is ``coverage_pct`` of the band
below the target.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from antenna_studio.core.errors import SolverError
from antenna_studio.core.results import PortResponse
from antenna_studio.solver.base import Solver
from antenna_studio.tuning.checks import Check, at_least, at_most, freq_check, info, num
from antenna_studio.tuning.resonance import Iteration, TuneResult

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class TunedVar:
    name: str
    lo: float
    hi: float
    frequency: bool = False  # scaled with the frequency (True) or searched for the match


@dataclass(frozen=True)
class Score:
    met: bool
    objective: float  # lower is better
    f_steer: float | None  # the frequency the frequency variables move: the dip, or the lower band edge
    text: str


@dataclass
class ProjectTuner:
    f0_ghz: float
    variables: tuple[TunedVar, ...]
    band: tuple[float, float] | None = None
    target_db: float = -10.0
    freq_tol: float = 0.01
    coverage_pct: float = 90.0
    max_iter: int = 20
    rel_step: float = 0.12
    placement_steps: int = 4  # most frequency moves before the shape search

    @property
    def knobs(self) -> list[str]:
        return [v.name for v in self.variables]

    def score(self, r: PortResponse) -> Score:
        f0, t = self.f0_ghz, self.target_db
        if self.band is None:
            k = r.dip_near(f0)
            fd, s0 = r.dip_freq(k), r.s11_at(f0)
            err = (fd - f0) / f0
            met = abs(err) <= self.freq_tol and s0 <= t
            obj = max(0.0, s0 - t) + 10 * max(0.0, abs(err) - self.freq_tol) / self.freq_tol
            return Score(met, obj, fd, f"dip {fd:.4f} GHz ({100 * err:+.2f}%), S11 at f0 {s0:.2f} dB")
        lo, hi = self.band
        inside = (r.f_ghz >= lo) & (r.f_ghz <= hi)
        sb = r.s11_db[inside] if inside.any() else np.array([r.s11_at(f0)])
        excess = np.maximum(0.0, sb - t)
        cov = 100.0 * float(np.mean(sb <= t))
        below = np.flatnonzero(r.s11_db <= t)
        edge = float(r.f_ghz[below[0]]) if below.size else None
        # nothing below the target yet: steer the dip to the band centre (as if it were the edge)
        steer = edge if edge is not None else r.dip_freq(r.dip_near(f0)) * lo / ((lo + hi) / 2)
        obj = float(np.mean(excess) + 0.25 * np.max(excess))
        met = cov >= self.coverage_pct
        edge_txt = "none" if edge is None else f"{edge:.4f} GHz"
        return Score(met, obj, steer, f"{cov:.0f}% of {lo:g}-{hi:g} GHz below {t:g} dB, lower edge {edge_txt}")

    def placement_better(self, new: tuple[Score, PortResponse], old: tuple[Score, PortResponse]) -> bool:
        """Whether a frequency move improved things enough to keep placing; by default, the objective."""
        return new[0].objective < old[0].objective

    def frequency_move(self, values: dict[str, float], sc: Score, r: PortResponse) -> bool:
        """Scale the frequency variables (in ``values``) to move ``sc.f_steer`` onto the target.
        Returns whether anything moved. Tuners for antennas with more than one resonance override this."""
        freq_vars = [v for v in self.variables if v.frequency]
        if not freq_vars or sc.f_steer is None:
            return False
        f_target = self.f0_ghz if self.band is None else self.band[0]
        factor = min(max(sc.f_steer / f_target, 0.8), 1.25)
        if abs(factor - 1) <= self.freq_tol / 2:
            return False
        moved = False
        for v in freq_vars:
            new = min(max(values[v.name] * factor, v.lo), v.hi)
            moved |= abs(new - values[v.name]) > 1e-9 * max(1.0, abs(new))
            values[v.name] = new
        return moved

    def checks(self, result: TuneResult) -> list[Check]:
        r, f0, t = result.response, self.f0_ghz, self.target_db
        if self.band is None:
            k = r.dip_near(f0)
            return [
                freq_check("S11 dip", r.dip_freq(k), f0, self.freq_tol),
                at_most(f"S11 at {f0:g} GHz", r.s11_at(f0), t),
            ]
        lo, hi = self.band
        inside = (r.f_ghz >= lo) & (r.f_ghz <= hi)
        cov = 100.0 * float(np.mean(r.s11_db[inside] <= t)) if inside.any() else 0.0
        worst = float(np.max(r.s11_db[inside])) if inside.any() else r.s11_at(f0)
        return [
            at_least(f"Share of {lo:.4g}–{hi:.4g} GHz below {num(t, 0)} dB", cov, self.coverage_pct, "%"),
            info(f"Worst S11 in {lo:.4g}–{hi:.4g} GHz", f"{num(worst)} dB"),
        ]

    def run(self, solver: Solver, start: Mapping[str, float]) -> TuneResult:
        values = {k: float(start[k]) for k in self.knobs}
        iterations: list[Iteration] = []
        seen: list[tuple[Score, dict[str, float], PortResponse]] = []
        failed = 0
        last: dict[str, float] = {}

        def budget() -> bool:
            return len(iterations) + failed < self.max_iter

        def evaluate(tag: str) -> tuple[Score, PortResponse] | None:
            nonlocal failed
            changes = {k: v for k, v in values.items() if last.get(k) != v}
            solver.set_variables(changes)
            last.update(changes)
            try:
                r = solver.solve()
            except SolverError as e:
                if not seen:
                    raise
                failed += 1
                log.warning("solve failed (%s), move rejected: %s", tag, str(e).splitlines()[0])
                return None
            sc = self.score(r)
            k = r.dip_near(self.f0_ghz)
            iterations.append(
                Iteration(
                    len(iterations) + 1,
                    dict(values),
                    r.dip_freq(k),
                    float(r.s11_db[k]),
                    r.zin_at(r.dip_freq(k)),
                    sc.f_steer or 0.0,
                    r.s11_at(self.f0_ghz),
                    metric=sc.objective,
                )
            )
            seen.append((sc, dict(values), r))
            log.info(
                "solve %d (%s): %s -> %s",
                len(iterations),
                tag,
                ", ".join(f"{k_}={v:.4g}" for k_, v in values.items()),
                sc.text,
            )
            return sc, r

        shape_vars = [v for v in self.variables if not v.frequency]

        first = evaluate("start")
        assert first is not None
        cur = first
        base = dict(values)
        for i in range(self.placement_steps):  # 1. frequency: keep a move only while it helps (the first one always)
            if cur[0].met or not budget() or not self.frequency_move(values, *cur):
                break
            nxt = evaluate("frequency")
            if nxt is None:
                values.update(base)
                break
            if i > 0 and not nxt[0].met and not self.placement_better(nxt, cur):
                values.update(base)
                log.info("the frequency move did not help; keeping the previous state")
                break
            cur, base = nxt, dict(values)

        steps = {v.name: self.rel_step for v in shape_vars}
        stalled = 0
        base = dict(values)
        while shape_vars and not cur[0].met and budget() and stalled < 2:  # 2. shape
            improved = False
            for v in shape_vars:
                for sign in (1, -1):
                    if cur[0].met or not budget():
                        break
                    values.update(base)
                    new = min(max(base[v.name] * (1 + sign * steps[v.name]), v.lo), v.hi)
                    if abs(new - base[v.name]) < 1e-9 * max(1.0, abs(new)):
                        continue
                    values[v.name] = new
                    trial = evaluate(f"{v.name} {'+' if sign > 0 else '-'}")
                    if trial is not None and (trial[0].met or trial[0].objective < cur[0].objective - 0.02):
                        cur, base, improved = trial, dict(values), True
                        break
                values.update(base)
            if cur[0].met:
                break
            if improved:
                stalled = 0
            else:
                stalled += 1
                steps = {k: s / 2 for k, s in steps.items()}
                log.info("no shape move helped; halving the steps")
            if budget() and self.frequency_move(values, *cur):  # the shape moved the frequency: bring it back
                trial = evaluate("frequency")
                if trial is not None and (trial[0].met or self.placement_better(trial, cur)):
                    cur, base = trial, dict(values)
                else:
                    values.update(base)

        sc, vals, r = min(seen, key=lambda e: (not e[0].met, e[0].objective))  # 3. the best state
        if vals != values or sc is not seen[-1][0]:
            log.info("restoring the best settings and solving once more")
            values.update(vals)
            final = evaluate("best")
            if final is not None:
                sc, r = final
        msg = f"{'target met' if sc.met else 'target not met'} after {len(iterations)} solve(s): {sc.text}"
        return TuneResult(sc.met, dict(values), r, iterations, msg)
