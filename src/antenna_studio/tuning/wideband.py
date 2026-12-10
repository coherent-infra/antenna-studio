"""Shape tuning for wideband antennas that must cover a band f0 .. k f0 (the Vivaldi).

A smooth objective drives the search: the mean dB by which S11 rises above ``good_db`` over the
target band, plus a quarter of the worst excess. Three stages, as in the original script:

1. size: scale the whole antenna so the lower -10 dB edge sits at f0 (frequencies scale as 1/size).
   With no -10 dB band reaching into the target band yet, the first -8 dB crossing stands in
   for the edge, so a poorly matched start still moves the right way;
2. shape: coordinate search over the shape variables, each stepped up and down by a relative
   step; a move is kept only if it lowers the objective, and all steps halve when a full round
   finds nothing better. The size is re-centred when the shape has moved the lower edge;
3. the best state is solved once more for the final results.

Targets: the lower -10 dB edge at most ``freq_tol`` above f0 (lower is fine: more band), at least
``coverage_pct`` of the band below -10 dB, and nothing in the band worse than ``worst_db``.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np

from antenna_studio.core.errors import SolverError
from antenna_studio.core.results import PortResponse
from antenna_studio.solver.base import Solver
from antenna_studio.tuning.checks import Check, at_least, at_most
from antenna_studio.tuning.resonance import Iteration, TuneResult

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class BandMetrics:
    f_low: float | None  # lower -10 dB edge of the band that reaches into the target band
    f_high: float | None
    coverage_pct: float  # share of the target band below -10 dB
    worst_db: float  # highest S11 in the target band
    excess_db: float  # the smooth objective (lower is better)
    edge_estimate: float | None  # f_low, or the first -8 dB crossing when there is no such band


def _crossing(f: np.ndarray, s: np.ndarray, i: int, level: float) -> float:
    """Frequency where S11 crosses ``level`` between samples i-1 and i (linear)."""
    if i == 0 or s[i] == s[i - 1]:
        return float(f[i])
    return float(f[i - 1] + (level - s[i - 1]) * (f[i] - f[i - 1]) / (s[i] - s[i - 1]))


def band_metrics(r: PortResponse, f0: float, factor: float, good_db: float = -12.0) -> BandMetrics:
    f, s = r.f_ghz, r.s11_db
    hi = factor * f0
    below = s <= -10.0
    runs: list[list[int]] = []
    for i in map(int, np.flatnonzero(below)):
        if runs and i - runs[-1][1] - 1 <= 2:  # a notch of two samples or fewer does not split a band
            runs[-1][1] = i
        else:
            runs.append([i, i])
    f_low = f_high = None
    if runs:

        def overlap(run: list[int]) -> float:
            return max(0.0, min(float(f[run[1]]), hi) - max(float(f[run[0]]), f0))

        cand = [rn for rn in runs if overlap(rn) >= 0.1 * (hi - f0) or f[rn[0]] <= f0 <= f[rn[1]]]
        if cand:
            i, j = min(cand, key=lambda rn: f[rn[0]])
            f_low = _crossing(f, s, i, -10.0)
            f_high = float(f[j]) if j == f.size - 1 else _crossing(f, s, j + 1, -10.0)
    inside = (f >= f0) & (f <= hi)
    sb = s[inside] if inside.any() else s
    excess = np.maximum(0.0, sb - good_db)
    estimate = f_low
    if estimate is None:
        k = np.flatnonzero(s <= -8.0)
        estimate = _crossing(f, s, int(k[0]), -8.0) if k.size else None
    return BandMetrics(
        f_low,
        f_high,
        100.0 * float(np.mean(sb <= -10.0)),
        float(np.max(sb)),
        float(np.mean(excess) + 0.25 * np.max(excess)),
        estimate,
    )


@dataclass(frozen=True)
class ShapeVar:
    name: str
    lo: float
    hi: float
    rel_step: float  # starting relative step


@dataclass
class ShapeTuner:
    f0_ghz: float
    scale_var: str
    scale_range: tuple[float, float]
    shape: tuple[ShapeVar, ...]
    band_factor: float = 3.0
    freq_tol: float = 0.04
    coverage_pct: float = 90.0
    worst_db: float = -8.0
    good_db: float = -12.0
    max_iter: int = 16
    target_db: float = -10.0  # the band level (reported; the targets above decide)
    _cache: dict[tuple[float, ...], tuple[Iteration, BandMetrics, PortResponse]] = field(default_factory=dict)

    @property
    def knobs(self) -> list[str]:
        return [self.scale_var, *(v.name for v in self.shape)]

    def _met(self, m: BandMetrics) -> bool:
        return (
            m.f_low is not None
            and m.f_low <= self.f0_ghz * (1 + self.freq_tol)
            and m.coverage_pct >= self.coverage_pct
            and m.worst_db <= self.worst_db
        )

    def checks(self, result: TuneResult) -> list[Check]:
        f0 = self.f0_ghz
        hi = self.band_factor * f0
        m = band_metrics(result.response, f0, self.band_factor, self.good_db)
        edge_limit = f0 * (1 + self.freq_tol)
        edge = (
            Check("Lower −10 dB edge", f"≤ {edge_limit:.4g} GHz", "no band reaches the target band", False)
            if m.f_low is None
            else Check("Lower −10 dB edge", f"≤ {edge_limit:.4g} GHz", f"{m.f_low:.4f} GHz", m.f_low <= edge_limit)
        )
        return [
            edge,
            at_least(f"Share of {f0:g}–{hi:g} GHz below −10 dB", m.coverage_pct, self.coverage_pct, "%"),
            at_most(f"Worst S11 in {f0:g}–{hi:g} GHz", m.worst_db, self.worst_db),
        ]

    def run(self, solver: Solver, start: Mapping[str, float]) -> TuneResult:
        f0 = self.f0_ghz
        x = dict(start)
        iterations: list[Iteration] = []
        self._cache.clear()
        last: dict[str, float] = {}

        def evaluate(tag: str) -> tuple[Iteration, BandMetrics, PortResponse]:
            key = tuple(round(x[k], 4) for k in self.knobs)
            if key in self._cache:
                return self._cache[key]
            changes = {k: v for k, v in x.items() if last.get(k) != v}
            solver.set_variables(changes)
            last.update(changes)
            r = solver.solve()
            m = band_metrics(r, f0, self.band_factor, self.good_db)
            k = r.dip_near(f0)
            it = Iteration(
                len(iterations) + 1, dict(x), r.dip_freq(k), float(r.s11_db[k]), r.zin_at(r.dip_freq(k)),
                m.edge_estimate or 0.0, r.s11_at(f0), metric=m.excess_db,
            )  # fmt: skip
            iterations.append(it)
            log.info(
                "solve %d (%s): %s -> lower edge %s, %.0f%% of %.3g-%.3g GHz below -10 dB, worst %.1f dB, "
                "excess %.2f dB",
                it.index,
                tag,
                ", ".join(f"{k_}={v:.3f}" for k_, v in x.items()),
                "none" if m.f_low is None else f"{m.f_low:.3f} GHz ({100 * (m.f_low - f0) / f0:+.1f}%)",
                m.coverage_pct,
                f0,
                self.band_factor * f0,
                m.worst_db,
                m.excess_db,
            )
            res = (it, m, r)
            self._cache[key] = res
            return res

        def recentre(m: BandMetrics) -> bool:
            if m.edge_estimate is None:
                return False
            if m.f_low is not None and abs(m.f_low - f0) / f0 <= self.freq_tol:
                return False
            s_old = x[self.scale_var]
            s_new = min(max(s_old * min(max(m.edge_estimate / f0, 0.7), 1.4), self.scale_range[0]), self.scale_range[1])
            if abs(s_new - s_old) < 2e-3:
                return False
            log.info("size scale %.3f -> %.3f (lower edge onto f0)", s_old, s_new)
            x[self.scale_var] = s_new
            return True

        def budget() -> bool:
            return len(iterations) + failed < self.max_iter

        failed = 0

        def attempt(tag: str) -> tuple[Iteration, BandMetrics, PortResponse] | None:
            """A trial solve; one HFSS refuses (the Student mesh limit, say) counts as a rejected move."""
            nonlocal failed
            try:
                return evaluate(tag)
            except SolverError as e:
                failed += 1
                log.warning("solve failed (%s), move rejected: %s", tag, str(e).splitlines()[0])
                return None

        cur = evaluate("start")
        for _ in range(3):  # 1. size
            if self._met(cur[1]) or not budget() or not recentre(cur[1]):
                break
            trial = attempt("size")
            if trial is None:
                x.update(cur[0].values)
                break
            cur = trial

        steps = {v.name: v.rel_step for v in self.shape}
        stalled = 0
        while not self._met(cur[1]) and budget() and stalled < 2:  # 2. shape
            improved = False
            for v in self.shape:
                if self._met(cur[1]) or not budget():
                    break
                for sign in (1, -1):
                    if not budget():
                        break
                    base = dict(cur[0].values)
                    new = min(max(base[v.name] * (1 + sign * steps[v.name]), v.lo), v.hi)
                    if abs(new - base[v.name]) < 1e-3:
                        continue
                    x.update(base)
                    x[v.name] = new
                    trial = attempt(f"{v.name} {'+' if sign > 0 else '-'}")
                    if trial is not None and trial[1].excess_db < cur[1].excess_db - 0.02:
                        cur, improved = trial, True
                        break
                x.update(cur[0].values)
            if self._met(cur[1]):
                break
            if improved:
                stalled = 0
            else:
                stalled += 1
                steps = {k: s / 2 for k, s in steps.items()}
                log.info("no shape move helped; halving the steps")
            if budget() and cur[1].f_low is not None and abs(cur[1].f_low - f0) / f0 > 2 * self.freq_tol:
                x.update(cur[0].values)
                if recentre(cur[1]):
                    trial = attempt("size")
                    if trial is not None and (trial[1].excess_db < cur[1].excess_db or self._met(trial[1])):
                        cur = trial

        # 3. the best state, solved last so the saved project shows it
        entries = list(self._cache.values())
        best = min(entries, key=lambda e: (not self._met(e[1]), e[1].excess_db))
        it, m, r = best
        if it is not iterations[-1]:
            log.info("restoring the best settings (solve %d) and solving once more", it.index)
            x.update(it.values)
            self._cache.clear()
            it, m, r = evaluate("best")
        ok = self._met(m)
        band = "none" if m.f_low is None else f"{m.f_low:.3f}-{m.f_high:.3f} GHz"
        msg = (
            f"{'targets met' if ok else 'targets not met'} after {len(iterations)} solve(s): -10 dB band {band}, "
            f"{m.coverage_pct:.0f}% of {f0:g}-{self.band_factor * f0:g} GHz covered, worst {m.worst_db:.1f} dB"
        )
        return TuneResult(ok, dict(it.values), r, iterations, msg)
