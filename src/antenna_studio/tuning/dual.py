"""Tuning antennas whose band is made of two resonances (U-slot patch).

The two modes are found as peaks of the input resistance: a mode shows as a peak of Re(Zin) even
when it is poorly matched, where an S11 dip may barely show. The lower mode is placed a quarter
of the way up the band and the upper mode a quarter of the way down.

Both modes depend on every placement variable, so they are placed together by Newton steps in
log space: ``J[i][j] = d ln f_i / d ln x_j``. The tuner starts from a given ``jacobian`` and
refines it after every placement solve with a Broyden update, so it adapts to the design. Each
step is the smallest change (least norm) that hits both targets, limited to ``max_log_step``.
The match is then searched as in :class:`ProjectTuner`, and the modes are placed again after
each round.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

from antenna_studio.core.results import PortResponse
from antenna_studio.tuning.project import ProjectTuner, Score

log = logging.getLogger(__name__)


def resistance_peaks(r: PortResponse, min_prominence_ohm: float = 5.0) -> list[float]:
    """Frequencies of the local maxima of Re(Zin) that stand at least ``min_prominence_ohm`` above
    the lowest point on each side before a higher value (the usual peak prominence)."""
    if r.zin is None:
        return []
    re = np.asarray(r.zin.real, dtype=float)
    out: list[float] = []
    n = len(re)
    for i in range(1, n - 1):
        if not (re[i] > re[i - 1] and re[i] >= re[i + 1]):
            continue
        j = i
        left = re[i]
        while j > 0 and re[j - 1] <= re[i]:
            j -= 1
            left = min(left, re[j])
        k = i
        right = re[i]
        while k < n - 1 and re[k + 1] <= re[i]:
            k += 1
            right = min(right, re[k])
        if re[i] - max(left, right) >= min_prominence_ohm:
            out.append(float(r.f_ghz[i]))
    return out


@dataclass
class DualResonanceTuner(ProjectTuner):
    place_vars: tuple[str, ...] = ("slot_ls", "slot_ws", "patch_L")
    # d ln f / d ln x, rows (lower mode, upper mode), columns place_vars
    jacobian: tuple[tuple[float, ...], tuple[float, ...]] = ((-0.24, -0.28, -0.37), (-0.12, 0.0, -0.48))
    place_frac: float = 0.25  # each mode this far into the band from its edge
    mode_tol: float = 0.012  # modes within this fraction of their targets are left alone
    max_log_step: float = 0.15  # largest change of ln(x) per placement step
    missing_step: float = 0.1  # when a mode is outside the sweep, ask for this change of ln(f)
    _j: np.ndarray | None = field(default=None, init=False, repr=False)
    _last: tuple[np.ndarray, np.ndarray] | None = field(default=None, init=False, repr=False)

    def targets(self) -> tuple[float, float]:
        assert self.band is not None, "DualResonanceTuner needs a band"
        lo, hi = self.band
        return lo + self.place_frac * (hi - lo), hi - self.place_frac * (hi - lo)

    def modes(self, r: PortResponse) -> tuple[float | None, float | None]:
        """The lower and upper modes: the two resistance peaks nearest the band. A single peak inside
        the band is both modes merged; a single peak outside it is one mode, the other out of the sweep."""
        lo, hi = self.band or (self.f0_ghz, self.f0_ghz)
        peaks = resistance_peaks(r)
        near = sorted(sorted(peaks, key=lambda f: max(lo - f, f - hi, 0.0))[:2])
        if len(near) == 2:
            return near[0], near[1]
        if len(near) == 1:
            f = near[0]
            if lo <= f <= hi:  # two close modes show as one peak: both are there
                return f, f
            return (f, None) if f < lo else (None, f)  # the other mode is outside the sweep
        return None, None

    placement_steps: int = 6

    def mode_error(self, r: PortResponse) -> float:
        """Largest |ln(f / target)| of the two modes; a mode outside the sweep counts as far off."""
        f_low, f_high = self.modes(r)
        t_low, t_high = self.targets()
        err = [abs(float(np.log(f / t))) if f is not None else 1.0 for f, t in ((f_low, t_low), (f_high, t_high))]
        return max(err)

    def placement_better(self, new: tuple[Score, PortResponse], old: tuple[Score, PortResponse]) -> bool:
        if new[0].objective < old[0].objective - 0.02:
            return True
        return self.mode_error(new[1]) < self.mode_error(old[1]) - 0.005

    def frequency_move(self, values: dict[str, float], sc: Score, r: PortResponse) -> bool:
        f_low, f_high = self.modes(r)
        t_low, t_high = self.targets()
        log.info(
            "modes: lower %s, upper %s (targets %.4g and %.4g GHz)",
            "not found" if f_low is None else f"{f_low:.4g} GHz",
            "not found" if f_high is None else f"{f_high:.4g} GHz",
            t_low,
            t_high,
        )
        if self._j is None:
            self._j = np.array(self.jacobian, dtype=float)
        x = np.log([values[k] for k in self.place_vars])
        if f_low is not None and f_high is not None and f_low != f_high:
            lf = np.log([f_low, f_high])
            if self._last is not None:  # Broyden: make J reproduce the last measured change
                dx, df = x - self._last[0], lf - self._last[1]
                if float(dx @ dx) > 1e-8:
                    self._j += np.outer(df - self._j @ dx, dx) / float(dx @ dx)
            self._last = (x, lf)
            want = np.log([t_low, t_high]) - lf
            if np.all(np.abs(want) <= self.mode_tol):
                return False
        else:
            self._last = None  # an unidentified state must not feed the update
            want = np.array(
                [
                    self.missing_step if f_low is None else np.log(t_low / f_low) * (0.5 if f_low == f_high else 1),
                    -self.missing_step if f_high is None else np.log(t_high / f_high) * (0.5 if f_low == f_high else 1),
                ]
            )
        j = self._j
        step = j.T @ np.linalg.solve(j @ j.T + 1e-4 * np.eye(2), want)  # least-norm Newton step
        biggest = float(np.max(np.abs(step)))
        if biggest > self.max_log_step:
            step *= self.max_log_step / biggest
        moved = False
        for k, dx in zip(self.place_vars, step, strict=True):
            v = next(t for t in self.variables if t.name == k)
            new = min(max(values[k] * float(np.exp(dx)), v.lo), v.hi)
            moved |= abs(new - values[k]) > 1e-9 * max(1.0, abs(new))
            values[k] = new
        return moved
