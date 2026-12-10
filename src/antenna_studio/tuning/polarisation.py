"""Circular-polarisation tuning for single-feed CP patches (truncated corners).

A corner-truncated square patch carries two orthogonal modes along its diagonals; the cut splits
their frequencies, and between them the field turns circular. Each solve reads the far field at
boresight over the whole frequency sweep (the sweep keeps its fields, so this costs no extra
solve) and from it the axial ratio curve AR(f). The tuner is model-free, like the original
script's main method:

* patch side: the CP point (the AR minimum) scales as 1/L, so L x f_CP / f0;
* corner cut: sets how deep the AR minimum is (too small a cut and the modes overlap, too large
  and they part). It is searched on the depth of the minimum: a step that does not deepen it is
  reversed and halved;
* quarter-wave transformer: at the CP point the two modes' impedances add to a nearly real R at
  the patch edge (the port impedance de-embedded through the lead and the transformer); the
  transformer moves towards Z_T = sqrt(50 R) (damped, in log impedance), with its width and
  quarter-wave length to match. It cannot cancel reactance, which is why the CP patch's match
  target is S11 <= -10 dB (see the CP patch model).

A closed-form alternative reads both modes' detunings from the field at f0 alone (``cp_state``,
after Garg et al., *Microstrip Antenna Design Handbook*, ch. 8). In HFSS the inset-fed patch did
not follow that two-mode model closely enough to steer by, so it is used only to report the hand.

If the targets are not met, the best state is restored and solved once more.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from antenna_studio.constants import C_MM_GHZ, Z0_OHM
from antenna_studio.core.results import PortResponse
from antenna_studio.core.transmission_lines import deembed, eps_eff_ms, microstrip_width_mm, microstrip_z_ohm
from antenna_studio.solver.base import Solver
from antenna_studio.tuning.checks import Check, at_most
from antenna_studio.tuning.resonance import Iteration, TuneResult

log = logging.getLogger(__name__)

AR_CAP_DB = 60.0


@dataclass(frozen=True)
class CpState:
    """Polarisation at boresight: axial ratio, hand, and the two modes' detunings (when resolvable)."""

    axial_ratio_db: float
    hand: str  # "RHCP" or "LHCP" (IEEE, wave along +z)
    x1: float | None  # mode along the cut diagonal (x + y)
    x2: float | None  # mode along the other diagonal (x - y)

    @property
    def split(self) -> float | None:
        return None if self.x1 is None or self.x2 is None else abs(self.x1 - self.x2)

    @property
    def mean(self) -> float | None:
        return None if self.x1 is None or self.x2 is None else 0.5 * (self.x1 + self.x2)


def cp_state(ex: complex, ey: complex) -> CpState:
    """Axial ratio, hand and mode detunings from the boresight field (E_x, E_y), e^{jwt} convention."""
    e_r = (ex + 1j * ey) / math.sqrt(2)
    e_l = (ex - 1j * ey) / math.sqrt(2)
    a, b = abs(e_r), abs(e_l)
    pure = abs(a - b) <= 1e-9 * max(a, b, 1e-30)  # equal circular parts: linear polarisation
    ar = AR_CAP_DB if pure else min(20 * math.log10((a + b) / abs(a - b)), AR_CAP_DB)
    hand = "RHCP" if a >= b else "LHCP"
    e1, e2 = (ex + ey) / math.sqrt(2), (ex - ey) / math.sqrt(2)
    if abs(e2) < 1e-12 * max(abs(e1), 1e-30):
        return CpState(ar, hand, None, None)
    rho = -e1 / e2
    if abs(rho.imag) < 1e-3:  # the modes are not split (or not resolvable)
        return CpState(ar, hand, None, None)
    x1 = (rho.real - 1.0) / rho.imag
    x2 = rho.imag + rho.real * x1
    return CpState(ar, hand, x1, x2)


def axial_ratio_db(ex: np.ndarray, ey: np.ndarray) -> np.ndarray:
    """Axial ratio (dB) from the field components, element by element."""
    a, b = np.abs(ex + 1j * ey), np.abs(ex - 1j * ey)
    with np.errstate(divide="ignore", invalid="ignore"):
        ar = 20 * np.log10((a + b) / np.abs(a - b))
    return np.minimum(np.nan_to_num(ar, nan=AR_CAP_DB, posinf=AR_CAP_DB), AR_CAP_DB)


@dataclass(frozen=True)
class ArCurve:
    f_ghz: np.ndarray
    ar_db: np.ndarray
    ex: np.ndarray
    ey: np.ndarray

    def at(self, f: float) -> float:
        return float(np.interp(f, self.f_ghz, self.ar_db))

    def minimum(self, lo: float, hi: float) -> tuple[float, float, bool]:
        """(frequency, depth, inside the window) of the lowest AR between ``lo`` and ``hi``."""
        f, ar = self.f_ghz, self.ar_db
        idx = np.flatnonzero((f >= lo) & (f <= hi))
        if idx.size == 0:
            idx = np.arange(f.size)
        j = int(idx[np.argmin(ar[idx])])
        interior = idx[0] < j < idx[-1]
        if not interior:
            return float(f[j]), float(ar[j]), False
        y0, y1, y2 = ar[j - 1], ar[j], ar[j + 1]
        den = y0 - 2 * y1 + y2
        shift = 0.5 * (y0 - y2) / den if den > 0 else 0.0
        shift = min(max(shift, -0.5), 0.5)
        fj = f[j] + shift * (f[j + 1] - f[j - 1]) / 2
        return float(fj), float(y1 - 0.25 * (y0 - y2) * shift), True

    def hand(self, f: float) -> str:
        j = int(np.argmin(np.abs(self.f_ghz - f)))
        return cp_state(complex(self.ex[j]), complex(self.ey[j])).hand


@dataclass(frozen=True)
class QuarterWaveFeed:
    """50 ohm lead from a fixed port, then a quarter-wave transformer up to the patch edge."""

    er: float
    h_mm: float
    feed_len_mm: float  # port to patch edge (fixed)
    feed_w_mm: float  # 50 ohm lead width
    zt_range: tuple[float, float] = (28.0, 120.0)
    width_var: str = "t_w"
    len_var: str = "t_len"

    def quarter(self, z: float, f0_ghz: float) -> dict[str, float]:
        """Width and quarter-wave length at f0 of a transformer of impedance ``z``."""
        w = microstrip_width_mm(self.er, self.h_mm, z)
        ee = eps_eff_ms(w / self.h_mm, self.er)
        return {self.width_var: w, self.len_var: C_MM_GHZ / f0_ghz / math.sqrt(ee) / 4}

    def edge_z(self, r: PortResponse, values: Mapping[str, float]) -> np.ndarray | None:
        """Impedance at the patch edge over the sweep, de-embedded through the lead and the transformer."""
        if r.zin is None:
            return None
        w_t, t_len = values[self.width_var], values[self.len_var]
        ee50 = eps_eff_ms(self.feed_w_mm / self.h_mm, self.er)
        z_t = microstrip_z_ohm(self.er, self.h_mm, w_t)
        ee_t = eps_eff_ms(w_t / self.h_mm, self.er)
        z = deembed(r.zin, r.f_ghz, self.feed_len_mm - t_len, ee50, Z0_OHM)
        return np.asarray(deembed(z, r.f_ghz, t_len, ee_t, z_t))


@dataclass
class CpTuner:
    f0_ghz: float
    feed: QuarterWaveFeed  # matched from R at the patch edge at the CP point
    length_var: str = "patch_L"
    cut_var: str = "cut_r"  # corner leg as a fraction of the patch side
    cut_range: tuple[float, float] = (0.04, 0.32)
    cut_step: float = 0.25  # relative step of the cut search
    cut_min_step: float = 0.03
    target_db: float = -10.0  # S11 at f0
    ar_target_db: float = 3.0  # boresight axial ratio at f0
    max_iter: int = 16
    damp: float = 0.75  # applied share of each transformer correction (in log impedance)
    length_range: tuple[float, float] = (0.85, 1.15)  # around the synthesized side
    window: tuple[float, float] = (0.8, 1.2)  # where the CP point is searched, x f0

    @property
    def knobs(self) -> list[str]:
        return [self.length_var, self.cut_var, self.feed.width_var, self.feed.len_var]

    def _cost(self, it: Iteration) -> float:
        ar = it.axial_ratio_db if it.axial_ratio_db is not None else 30.0
        return (
            max(0.0, it.s11_f0_db - self.target_db) / 3.0 + 2.0 * max(0.0, ar - self.ar_target_db) / self.ar_target_db
        )

    def _met(self, it: Iteration) -> bool:
        ar = it.axial_ratio_db
        return ar is not None and ar <= self.ar_target_db and it.s11_f0_db <= self.target_db

    def _record(self, i: int, values: Mapping[str, float], r: PortResponse, c: ArCurve | None) -> Iteration:
        k = r.dip_near(self.f0_ghz)
        f_dip = r.dip_freq(k)
        return Iteration(
            i,
            dict(values),
            f_dip,
            float(r.s11_db[k]),
            r.zin_at(f_dip),
            f_dip,
            r.s11_at(self.f0_ghz),
            axial_ratio_db=None if c is None else c.at(self.f0_ghz),
        )

    def _read(self, solver: Solver) -> ArCurve | None:
        read = getattr(solver, "boresight_sweep", None)
        data = read() if callable(read) else None
        if data is None:
            return None
        f, ex, ey = (np.asarray(a) for a in data)
        return ArCurve(f, axial_ratio_db(ex, ey), ex, ey)

    def checks(self, result: TuneResult) -> list[Check]:
        if not result.iterations:
            return []
        it, f0 = result.iterations[-1], self.f0_ghz
        return [
            at_most(f"S11 at {f0:g} GHz", it.s11_f0_db, self.target_db),
            at_most(f"Axial ratio at {f0:g} GHz (boresight)", it.axial_ratio_db, self.ar_target_db),
        ]

    def run(self, solver: Solver, start: Mapping[str, float]) -> TuneResult:
        values = dict(start)
        solver.set_variables(values)
        f0 = self.f0_ghz
        l_lo, l_hi = (r * values[self.length_var] for r in self.length_range)
        iterations: list[Iteration] = []
        best: Iteration | None = None
        response: PortResponse | None = None
        message = f"target not met in {self.max_iter} solves"
        cut_best: tuple[float, float] | None = None  # (cut, AR minimum)
        cut_dir, cut_scale, cut_done = 1.0, 1.0, False

        for i in range(1, self.max_iter + 1):
            response = solver.solve()
            curve = self._read(solver)
            it = self._record(i, values, response, curve)
            iterations.append(it)
            if best is None or self._cost(it) < self._cost(best):
                best = it
            if curve is None:
                message = "the far field at boresight could not be read, so the polarisation cannot be tuned"
                break
            f_cp, ar_min, interior = curve.minimum(self.window[0] * f0, self.window[1] * f0)
            z_cp = response.zin_at(f_cp)
            log.info(
                "solve %d: %s -> AR at f0 %.2f dB, lowest AR %.2f dB at %.4f GHz (%+.2f%%%s) %s, S11 at f0 %.2f dB%s",
                i,
                ", ".join(f"{k}={v:.4f}" for k, v in values.items()),
                it.axial_ratio_db,
                ar_min,
                f_cp,
                100 * (f_cp - f0) / f0,
                "" if interior else ", sweep window edge",
                curve.hand(f_cp),
                it.s11_f0_db,
                "" if z_cp is None else f", Zin at the CP point {z_cp.real:.1f}{z_cp.imag:+.1f}j ohm",
            )
            if self._met(it):
                return TuneResult(
                    True,
                    values,
                    response,
                    iterations,
                    f"targets met after {i} solve(s): axial ratio {it.axial_ratio_db:.2f} dB {curve.hand(f0)}",
                )

            new: dict[str, float] = {}
            # 1. CP point onto f0 (an edge minimum still shows which way it lies)
            k = r_clamp(f_cp / f0, 0.9, 1.1)
            new[self.length_var] = r_clamp(values[self.length_var] * k, l_lo, l_hi)
            # 2. corner cut: search on the depth of the AR minimum, once the minimum is a real one
            if interior and not cut_done:
                cut = values[self.cut_var]
                if cut_best is None or ar_min < cut_best[1] - 0.3:
                    cut_best = (cut, ar_min)
                else:
                    cut_dir, cut_scale = -cut_dir, 0.5 * cut_scale
                if cut_best[1] <= 0.5 * self.ar_target_db or cut_scale * self.cut_step < self.cut_min_step:
                    cut_done = True
                    new[self.cut_var] = cut_best[0]
                else:
                    move = 1 + cut_dir * cut_scale * self.cut_step
                    new[self.cut_var] = r_clamp(cut_best[0] * move, *self.cut_range)
            # 3. transformer from the edge resistance at the CP point (it moves onto f0 with the rescale)
            if interior:
                ze = self.feed.edge_z(response, values)
                if ze is not None:
                    r_edge = float(np.interp(f_cp, response.f_ghz, ze.real))
                    if r_edge > 0:
                        zt = microstrip_z_ohm(self.feed.er, self.feed.h_mm, values[self.feed.width_var])
                        target = math.sqrt(Z0_OHM * r_edge)
                        zt_new = r_clamp(zt * (target / zt) ** self.damp, *self.feed.zt_range)
                        if abs(zt_new - zt) > 0.2:
                            new.update(self.feed.quarter(zt_new, f0))
                            log.info("edge resistance %.1f ohm at the CP point -> transformer %.1f ohm", r_edge, zt_new)
            changes = {k_: v for k_, v in new.items() if abs(v - values[k_]) > 1e-4}
            if not changes:
                message = "every knob has settled or is at its limit"
                break
            values.update(changes)
            solver.set_variables(changes)
            log.info("next: %s", ", ".join(f"{k_}={v:.4f}" for k_, v in changes.items()))

        assert response is not None
        assert best is not None
        if best.values != values:
            log.info("restoring the best settings (solve %d) and solving once more", best.index)
            values = dict(best.values)
            solver.set_variables(values)
            response = solver.solve()
            iterations.append(self._record(len(iterations) + 1, values, response, self._read(solver)))
        return TuneResult(False, values, response, iterations, message)


def r_clamp(x: float, lo: float, hi: float) -> float:
    return min(max(x, lo), hi)
