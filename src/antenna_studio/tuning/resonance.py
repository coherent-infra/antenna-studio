"""Resonance-and-match tuning for single-port resonant antennas.

Each iteration solves once, then
  * scales the resonant length by f_res / f0 (resonance moves inversely with length), and
  * moves the matching knob, if the antenna has one and the match is not yet good enough.

Two matching strategies:

``InsetMatch`` (inset-fed patches)
    Reads the input resistance R at resonance and inverts the cavity model
    R(y) = R_edge cos^2(pi y / L) to get the inset depth for 50 ohm directly. The original
    script only had |S11| and had to guess whether R was too high or too low; it flipped the
    direction and halved the step after failed guesses. Knowing R removes the guess.

``StepMatch`` (knobs with no closed form: Yagi reflector spacing, printed-monopole ground gap)
    Steps the knob, keeps the best |S11| seen, reverses and halves the step when a move makes
    things worse.

Goals: ``"resonance"`` (narrowband antennas) needs the deepest S11 dip within ``freq_tol`` of f0
and at most ``target_db`` deep. ``"band"`` (wideband antennas such as printed monopoles, whose
deepest dip can jump between several shallow minima) needs S11 at f0 at most ``target_db`` and
steers the length by the centre of the -10 dB band instead of the dip.

When the frequency error changes sign between two solves, the next length is interpolated
between them (secant) instead of scaled again, which stops the length from oscillating.

If the targets are not met within ``max_iter`` solves, the best settings seen are restored and
solved once more, so the saved project always shows the best result.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from antenna_studio.constants import Z0_OHM
from antenna_studio.core.results import PortResponse
from antenna_studio.solver.base import Solver

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class InsetMatch:
    var: str  # inset depth variable
    length_var: str  # patch length variable, for the cavity model
    lo_frac: float = 0.02  # bounds as fractions of the patch length
    hi_frac: float = 0.45
    z0: float = Z0_OHM

    def bounds(self, values: Mapping[str, float]) -> tuple[float, float]:
        length = values[self.length_var]
        return self.lo_frac * length, self.hi_frac * length


@dataclass(frozen=True)
class StepMatch:
    var: str
    lo: float
    hi: float
    step: float

    def bounds(self, values: Mapping[str, float]) -> tuple[float, float]:
        return self.lo, self.hi


Match = InsetMatch | StepMatch


@dataclass(frozen=True)
class Iteration:
    index: int
    values: dict[str, float]
    f_res_ghz: float  # deepest dip
    s11_min_db: float
    zin_ohm: complex | None  # at the deepest dip
    f_steer_ghz: float = 0.0  # frequency the length is steered by (dip, or band centre)
    s11_f0_db: float = 0.0  # S11 at the design frequency


@dataclass
class TuneResult:
    success: bool
    values: dict[str, float]
    response: PortResponse
    iterations: list[Iteration] = field(default_factory=list)
    message: str = ""

    @property
    def solves(self) -> int:
        return len(self.iterations)


@dataclass
class ResonanceTuner:
    f0_ghz: float
    length_var: str
    match: Match | None = None
    target_db: float = -15.0
    freq_tol: float = 0.007  # relative
    max_iter: int = 12
    min_length: float = 1e-3
    goal: Literal["resonance", "band"] = "resonance"

    def _ferr(self, it: Iteration) -> float:
        return (it.f_steer_ghz - self.f0_ghz) / self.f0_ghz

    def _s11(self, it: Iteration) -> float:
        """The S11 figure the goal judges: the dip depth, or the value at f0."""
        return it.s11_min_db if self.goal == "resonance" else it.s11_f0_db

    def _cost(self, it: Iteration) -> float:
        """Lower is better."""
        shortfall = max(0.0, self._s11(it) - self.target_db)
        if self.goal == "band":
            return shortfall + 0.1 * abs(self._ferr(it)) / self.freq_tol
        return 10.0 * max(0.0, abs(self._ferr(it)) - self.freq_tol) / self.freq_tol + shortfall

    def _met(self, it: Iteration) -> bool:
        if self.goal == "band":
            return it.s11_f0_db <= self.target_db
        return abs(self._ferr(it)) <= self.freq_tol and it.s11_min_db <= self.target_db

    def _record(self, i: int, values: Mapping[str, float], r: PortResponse) -> Iteration:
        steer = r.f_res_ghz
        if self.goal == "band":
            band = r.band(-10.0)
            if band is not None:
                steer = 0.5 * (band[0] + band[1])
        return Iteration(
            i, dict(values), r.f_res_ghz, r.s11_min_db, r.zin_at(r.f_res_ghz), steer, r.s11_at(self.f0_ghz)
        )

    def _next_length(self, it: Iteration, history: list[Iteration]) -> float:
        """Scale by f/f0; once two solves bracket f0, interpolate between them instead."""
        length = it.values[self.length_var]
        ferr = self._ferr(it)
        for prev in reversed(history[:-1]):
            p_err = self._ferr(prev)
            p_len = prev.values[self.length_var]
            if p_err * ferr < 0 and p_len != length and prev.f_steer_ghz != it.f_steer_ghz:
                guess = length + (self.f0_ghz - it.f_steer_ghz) * (p_len - length) / (prev.f_steer_ghz - it.f_steer_ghz)
                lo, hi = sorted((length, p_len))
                return min(max(guess, lo), hi)
        return max(self.min_length, length * it.f_steer_ghz / self.f0_ghz)

    # ------------------------------------------------------------------
    def _inset(self, m: InsetMatch, values: Mapping[str, float], zin: complex | None) -> float | None:
        if zin is None or zin.real <= 0:
            return None
        y, length = values[m.var], values[m.length_var]
        c2 = math.cos(math.pi * y / length) ** 2
        if c2 < 1e-6:
            return None
        r_edge = zin.real / c2
        if r_edge <= m.z0:
            return 0.0  # even the edge is below z0: as shallow as allowed
        return length / math.pi * math.acos(math.sqrt(m.z0 / r_edge))

    def run(self, solver: Solver, start: Mapping[str, float]) -> TuneResult:
        values = dict(start)
        solver.set_variables(values)
        iterations: list[Iteration] = []
        step_dir, step_scale, fails = 1.0, 1.0, 0
        inset_damp = 1.0
        best: Iteration | None = None
        message = f"target not met in {self.max_iter} solves"
        response: PortResponse | None = None

        for i in range(1, self.max_iter + 1):
            response = solver.solve()
            it = self._record(i, values, response)
            iterations.append(it)
            ferr = self._ferr(it)
            s_metric = self._s11(it)
            log.info(
                "solve %d: %s -> %s %.4f GHz (%+.2f%%), S11 min %.2f dB, at f0 %.2f dB%s",
                i,
                ", ".join(f"{k}={v:.3f}" for k, v in values.items()),
                "resonance" if self.goal == "resonance" else "band centre",
                it.f_steer_ghz,
                100 * ferr,
                it.s11_min_db,
                it.s11_f0_db,
                f", Zin {it.zin_ohm.real:.1f}{it.zin_ohm.imag:+.1f}j ohm" if it.zin_ohm is not None else "",
            )
            improved = best is None or self._cost(it) < self._cost(best)
            if improved:
                best = it
            if self._met(it):
                return TuneResult(True, values, response, iterations, f"targets met after {i} solve(s)")

            new: dict[str, float] = {}
            if abs(ferr) > self.freq_tol:
                new[self.length_var] = self._next_length(it, iterations)

            if self.match is not None and s_metric > self.target_db:
                lo, hi = self.match.bounds({**values, **new})
                x = values[self.match.var]
                if isinstance(self.match, InsetMatch):
                    target = self._inset(self.match, values, it.zin_ohm)
                    if target is None:
                        log.warning("no input impedance at resonance; the inset cannot be corrected")
                    else:
                        if not improved:
                            inset_damp = max(0.125, inset_damp * 0.5)
                        new[self.match.var] = x + inset_damp * (target - x)
                else:
                    if not improved:
                        step_dir, fails = -step_dir, fails + 1
                        if fails >= 2:
                            step_scale, fails = step_scale * 0.5, 0
                    g = 10 ** (s_metric / 20)
                    move = step_scale * self.match.step * min(1.0, max(0.25, g / 0.3))
                    base = best.values[self.match.var] if best is not None else x
                    new[self.match.var] = base + step_dir * move
                if self.match.var in new:
                    new[self.match.var] = min(max(new[self.match.var], lo), hi)

            changes = {k: v for k, v in new.items() if abs(v - values[k]) > 1e-4}
            if not changes:
                message = (
                    "frequency is on target; this antenna has no matching knob, so its S11 depth is set by its physics"
                    if self.match is None
                    else "the matching knob is at its limit and cannot move further"
                )
                break
            values.update(changes)
            solver.set_variables(changes)
            log.info("next: %s", ", ".join(f"{k}={v:.3f}" for k, v in changes.items()))

        assert response is not None
        assert best is not None
        if best.values != values:
            log.info("restoring the best settings (solve %d) and solving once more", best.index)
            values = dict(best.values)
            solver.set_variables(values)
            response = solver.solve()
            iterations.append(self._record(len(iterations) + 1, values, response))
        return TuneResult(False, values, response, iterations, message)
