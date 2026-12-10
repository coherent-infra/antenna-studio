"""Tuning for the microstrip-fed slot: every knob is set from its own law, using the impedance where
the feed line crosses the slot.

The port impedance is de-embedded along the feed (50 ohm, then the transformer) to the crossing:
Z_c = Z0 (Z_in - j Z0 tan bl) / (Z0 - j Z_in tan bl). There the slot appears as a series load,
plus the open stub beyond it:

* slot length: the slot's own resonance is the peak of Re Z_c (searched within 0.75-1.25 f0);
  it scales as 1/L, so L x f_slot / f0;
* feed offset: the slot voltage falls as cos(pi x / L) from its centre, so the coupled
  resistance is R_c cos^2(pi x / L); the offset that gives 50 ohm follows from the present one;
* quarter-wave transformer: what the offset cannot do (it is at its limit, and the resistance is
  still more than 10 % off 50 ohm) the last quarter wave of feed before the crossing does,
  Z_T = sqrt(50 R). The transformer line carries on past the slot as the stub;
* stub length: the open stub adds X = -Z_T cot(b_T (l + dl_open)) in series; the new length
  cancels the reactance at f0.

Matching starts once the slot resonance is within 3x ``freq_tol`` of f0. Corrections are damped
(``damp``). If the targets are not met, the best state is restored and solved once more.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from antenna_studio.constants import C_MM_GHZ, Z0_OHM
from antenna_studio.core.results import PortResponse
from antenna_studio.core.transmission_lines import (
    deembed,
    eps_eff_ms,
    microstrip_width_mm,
    microstrip_z_ohm,
    open_end_ext,
)
from antenna_studio.solver.base import Solver
from antenna_studio.tuning.checks import Check, at_most, freq_check
from antenna_studio.tuning.resonance import Iteration, TuneResult

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Line:
    z: float
    width_mm: float
    eps_eff: float
    quarter_mm: float  # a quarter guided wavelength at f0
    open_ext_mm: float  # open-end extension

    @property
    def beta(self) -> float:
        """Phase constant at f0 (rad/mm)."""
        return math.pi / 2 / self.quarter_mm


@dataclass
class SlotTuner:
    f0_ghz: float
    er: float
    h_mm: float
    feed_len_mm: float  # port to slot centre line (fixed)
    length_var: str = "slot_L"
    offset_var: str = "feed_x"
    stub_var: str = "stub_len"
    xfmr_w_var: str = "t_w"
    xfmr_len_var: str = "t_len"
    target_db: float = -15.0
    freq_tol: float = 0.01
    max_iter: int = 14
    damp: float = 0.8
    offset_max: float = 0.35  # of the slot length
    zt_range: tuple[float, float] = (25.0, 120.0)  # realisable transformer impedances
    stub_range: tuple[float, float] = (0.05, 0.48)  # of the transformer line's guided wavelength
    length_range: tuple[float, float] = (0.75, 1.33)

    def line(self, z: float) -> Line:
        w = microstrip_width_mm(self.er, self.h_mm, z)
        ee = eps_eff_ms(w / self.h_mm, self.er)
        return Line(z, w, ee, C_MM_GHZ / self.f0_ghz / math.sqrt(ee) / 4, open_end_ext(w / self.h_mm, ee, self.h_mm))

    def _xfmr(self, values: Mapping[str, float]) -> Line:
        return self.line(microstrip_z_ohm(self.er, self.h_mm, values[self.xfmr_w_var]))

    @property
    def knobs(self) -> list[str]:
        return [self.length_var, self.offset_var, self.stub_var, self.xfmr_w_var, self.xfmr_len_var]

    def _ferr(self, it: Iteration) -> float:
        return (it.f_res_ghz - self.f0_ghz) / self.f0_ghz

    def _cost(self, it: Iteration) -> float:
        return 10.0 * max(0.0, abs(self._ferr(it)) - self.freq_tol) / self.freq_tol + max(
            0.0, it.s11_min_db - self.target_db
        )

    def _met(self, it: Iteration) -> bool:
        return abs(self._ferr(it)) <= self.freq_tol and it.s11_min_db <= self.target_db

    def _record(self, i: int, values: Mapping[str, float], r: PortResponse) -> Iteration:
        k = r.dip_near(self.f0_ghz)
        f_dip = r.dip_freq(k)
        return Iteration(i, dict(values), f_dip, float(r.s11_db[k]), r.zin_at(f_dip), f_dip, r.s11_at(self.f0_ghz))

    def crossing(self, r: PortResponse, values: Mapping[str, float]) -> np.ndarray | None:
        """Impedance at the slot crossing over the sweep."""
        if r.zin is None:
            return None
        t = self._xfmr(values)
        t_len = values[self.xfmr_len_var]
        z = deembed(r.zin, r.f_ghz, self.feed_len_mm - t_len, self.line(Z0_OHM).eps_eff)
        return np.asarray(deembed(z, r.f_ghz, t_len, t.eps_eff, t.z))

    def checks(self, result: TuneResult) -> list[Check]:
        if not result.iterations:
            return []
        it = result.iterations[-1]
        return [
            freq_check("Resonance", it.f_steer_ghz, self.f0_ghz, self.freq_tol),
            at_most("S11 at resonance", it.s11_min_db, self.target_db),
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

        for i in range(1, self.max_iter + 1):
            response = solver.solve()
            it = self._record(i, values, response)
            iterations.append(it)
            zc = self.crossing(response, values)
            if zc is None:
                message = "the solver gave no input impedance, so the slot cannot be tuned"
                break
            f = response.f_ghz
            win = (f >= 0.75 * f0) & (f <= 1.25 * f0)
            idx = np.flatnonzero(win) if win.any() else np.arange(f.size)
            k = idx[np.argmax(zc.real[idx])]
            f_slot = float(f[k])
            z_f0 = complex(np.interp(f0, f, zc.real), np.interp(f0, f, zc.imag))
            log.info(
                "solve %d: %s -> dip %.4f GHz (%+.2f%%), S11 min %.2f dB, at f0 %.2f dB; "
                "slot resonance %.4f GHz (R %.1f ohm), Z at the crossing %.1f%+.1fj ohm",
                i,
                ", ".join(f"{k_}={v:.3f}" for k_, v in values.items()),
                it.f_res_ghz,
                100 * self._ferr(it),
                it.s11_min_db,
                it.s11_f0_db,
                f_slot,
                zc.real[k],
                z_f0.real,
                z_f0.imag,
            )
            if best is None or self._cost(it) < self._cost(best):
                best = it
            if self._met(it):
                return TuneResult(True, values, response, iterations, f"targets met after {i} solve(s)")

            new: dict[str, float] = {}
            length = values[self.length_var]
            s_err = (f_slot - f0) / f0
            if abs(s_err) > self.freq_tol:
                new[self.length_var] = min(max(length * min(max(f_slot / f0, 0.88), 1.12), l_lo), l_hi)
            if abs(s_err) <= 3 * self.freq_tol:
                # resistance: offset from the slot centre, R = R_c cos^2(pi x / L)
                x = values[self.offset_var]
                w50 = self.line(Z0_OHM).width_mm
                x_max = min(self.offset_max * length, length / 2 - w50 / 2 - 0.5)
                r_after = z_f0.real
                if z_f0.real > 1.0:
                    c = math.cos(math.pi * x / length) * math.sqrt(Z0_OHM / z_f0.real)
                    c = min(max(c, math.cos(math.pi * x_max / length)), 1.0)
                    x_new = length / math.pi * math.acos(c)
                    x_new = min(max(x + self.damp * (x_new - x), 0.0), x_max)
                    r_after = (
                        z_f0.real
                        * (math.cos(math.pi * x_new / length) / max(math.cos(math.pi * x / length), 1e-3)) ** 2
                    )
                    new[self.offset_var] = x_new
                # what the offset cannot do: the transformer (the crossing R is behind it already)
                t_old = self._xfmr(values)
                t_new = t_old
                at_limit = new.get(self.offset_var, x) >= 0.97 * x_max or new.get(self.offset_var, x) <= 0.01
                if at_limit and r_after > 0 and abs(r_after - Z0_OHM) > 0.1 * Z0_OHM:
                    zt = min(max(math.sqrt(Z0_OHM * r_after), self.zt_range[0]), self.zt_range[1])
                    zt = t_old.z + self.damp * (zt - t_old.z)
                    if abs(zt - t_old.z) > 0.5:
                        t_new = self.line(zt)
                        new[self.xfmr_w_var] = t_new.width_mm
                        new[self.xfmr_len_var] = t_new.quarter_mm
                        log.info("offset at its limit, R %.1f ohm -> transformer %.1f ohm", r_after, zt)
                # reactance: the open stub's series reactance cancels the rest
                st = values[self.stub_var]
                xs_old = -t_old.z / math.tan(t_old.beta * (st + t_old.open_ext_mm))
                xs_new = xs_old - z_f0.imag
                bl = math.atan2(1.0, -xs_new / t_new.z)  # in (0, pi), cot(bl) = -xs_new / Z_T
                lam_g = 4 * t_new.quarter_mm
                lo, hi = (r * lam_g for r in self.stub_range)
                st_new = min(max(bl / t_new.beta - t_new.open_ext_mm, lo), hi)
                new[self.stub_var] = st + self.damp * (st_new - st)

            changes = {k_: v for k_, v in new.items() if abs(v - values[k_]) > 1e-4}
            if not changes:
                message = (
                    f"the slot resonance asks for {self.length_var} outside {l_lo:.2f}-{l_hi:.2f}"
                    if abs(s_err) > self.freq_tol
                    else "every knob is at its limit and cannot move further"
                )
                break
            values.update(changes)
            solver.set_variables(changes)
            log.info("next: %s", ", ".join(f"{k_}={v:.3f}" for k_, v in changes.items()))

        assert response is not None
        if best is not None and best.values != values:
            log.info("restoring the best settings (solve %d) and solving once more", best.index)
            values = dict(best.values)
            solver.set_variables(values)
            response = solver.solve()
            iterations.append(self._record(len(iterations) + 1, values, response))
        return TuneResult(False, values, response, iterations, message)
