"""Notch tuning for band-notched wideband antennas (BSFA): centre the band-stop notch on f0.

The notch is the S11 maximum within 0.75-1.25 f0. The stubs are quarter-wave resonators, so the
notch frequency scales as 1 / (Ls + c0), where c0 is the part of the electrical stub length that
is not in Ls (the junction and the open end): (Ls + c0) x f_notch / f0. Success: the notch within
``freq_tol`` of f0 and real (S11 there above ``notch_db``), with the band matched on both sides
(S11 at most ``target_db`` at ``shoulders`` x f0). Only the stub length is tuned: a band that is
not matched outside the notch is reported, not fixed.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from antenna_studio.core.results import PortResponse
from antenna_studio.solver.base import Solver
from antenna_studio.tuning.checks import Check, at_least, at_most, freq_check
from antenna_studio.tuning.resonance import Iteration, TuneResult

log = logging.getLogger(__name__)


def notch_peak(r: PortResponse, f0: float) -> tuple[float, float]:
    """(frequency, S11) of the highest S11 within 0.75-1.25 f0, refined between samples."""
    f, s = r.f_ghz, r.s11_db
    idx = np.flatnonzero((f >= 0.75 * f0) & (f <= 1.25 * f0))
    if idx.size == 0:
        idx = np.arange(f.size)
    j = int(idx[np.argmax(s[idx])])
    if 0 < j < f.size - 1:
        y0, y1, y2 = s[j - 1], s[j], s[j + 1]
        den = y0 - 2 * y1 + y2
        if den < 0:
            shift = min(max(0.5 * (y0 - y2) / den, -0.5), 0.5)
            return float(f[j] + shift * (f[j + 1] - f[j - 1]) / 2), float(y1 - 0.25 * (y0 - y2) * shift)
    return float(f[j]), float(s[j])


@dataclass
class NotchTuner:
    f0_ghz: float
    length_var: str = "Ls"
    c0_mm: float = 2.0
    freq_tol: float = 0.01
    notch_db: float = -10.0
    max_iter: int = 8
    length_range: tuple[float, float] = (1.0, 60.0)  # mm
    target_db: float = -10.0  # the band level outside the notch
    shoulders: tuple[float, float] = (0.8, 1.2)  # x f0, where the band must be matched

    @property
    def knobs(self) -> list[str]:
        return [self.length_var]

    def checks(self, result: TuneResult) -> list[Check]:
        f0, r = self.f0_ghz, result.response
        fp, sp = notch_peak(r, f0)
        out = [
            freq_check("Notch", fp, f0, self.freq_tol),
            at_least("S11 at the notch", sp, self.notch_db, "dB"),
        ]
        for k in self.shoulders:
            out.append(at_most(f"S11 at {k * f0:.3g} GHz (band around the notch)", r.s11_at(k * f0), self.target_db))
        return out

    def run(self, solver: Solver, start: Mapping[str, float]) -> TuneResult:
        f0 = self.f0_ghz
        values = dict(start)
        solver.set_variables(values)
        iterations: list[Iteration] = []
        best: tuple[float, Iteration, PortResponse] | None = None
        message = f"notch not centred in {self.max_iter} solves"
        for i in range(1, self.max_iter + 1):
            r = solver.solve()
            fp, sp = notch_peak(r, f0)
            it = Iteration(i, dict(values), fp, sp, r.zin_at(fp), fp, r.s11_at(f0))
            iterations.append(it)
            err = (fp - f0) / f0
            log.info(
                "solve %d: %s=%.3f -> notch %.4f GHz (%+.2f%%), S11 there %.2f dB",
                i, self.length_var, values[self.length_var], fp, 100 * err, sp,
            )  # fmt: skip
            if best is None or abs(err) < best[0]:
                best = (abs(err), it, r)
            if abs(err) <= self.freq_tol and sp > self.notch_db:
                lo, hi = (r.s11_at(k * f0) for k in self.shoulders)
                if max(lo, hi) <= self.target_db:
                    msg = f"notch centred after {i} solve(s), S11 {sp:.1f} dB there"
                    return TuneResult(True, values, r, iterations, msg)
                msg = (
                    f"notch centred after {i} solve(s), but the band around it is not matched: S11 "
                    f"{lo:.1f} dB at {self.shoulders[0] * f0:.3g} GHz, {hi:.1f} dB at {self.shoulders[1] * f0:.3g} GHz"
                )
                return TuneResult(False, values, r, iterations, msg)
            ls = values[self.length_var]
            new = min(max((ls + self.c0_mm) * fp / f0 - self.c0_mm, self.length_range[0]), self.length_range[1])
            if abs(new - ls) < 1e-3:
                message = (
                    f"the notch is on f0 but shallow: S11 there stays below {self.notch_db:g} dB"
                    if abs(err) <= self.freq_tol
                    else "the stub length cannot move further"
                )
                break
            values[self.length_var] = new
            solver.set_variables({self.length_var: new})
        assert best is not None
        _, it, r = best
        if it.values != values:
            log.info("restoring the best stub length (solve %d) and solving once more", it.index)
            values = dict(it.values)
            solver.set_variables(values)
            r = solver.solve()
            fp, sp = notch_peak(r, f0)
            iterations.append(Iteration(len(iterations) + 1, dict(values), fp, sp, r.zin_at(fp), fp, r.s11_at(f0)))
        return TuneResult(False, values, r, iterations, message)
