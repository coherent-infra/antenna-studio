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

``"centre"`` (wideband patches) is ``"resonance"`` steered by the centre of the -10 dB band.

``Refine`` (optional) runs once frequency and match are on target: it steps one more variable to
raise a figure of merit, the -10 dB fractional bandwidth (U-slot arms) or the peak gain (EBG cell
gap), keeping frequency and match corrected after every move. It keeps the best value, reverses
and halves the step when a move does not help, and stops when the step is below ``min_step``.
The final settings are the on-target state with the best figure of merit.

When the frequency error changes sign between two solves, the next length is interpolated
between them (secant) instead of scaled again, which stops the length from oscillating.

If the targets are not met within ``max_iter`` solves, the best settings seen are restored and
solved once more, so the saved project always shows the best result.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Literal

from antenna_studio.constants import Z0_OHM
from antenna_studio.core.results import PortResponse
from antenna_studio.solver.base import Solver
from antenna_studio.tuning.checks import Check, at_least, at_most, freq_check, info, num

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class InsetMatch:
    """Inset depth from the measured input resistance, through the cavity model.

    ``z0`` is the resistance each element should have. For an array, ``scale`` and ``invert``
    say how the feed network maps the element resistance R_el to the measured input R_in:
    R_in = R_el / scale, or R_in = scale / R_el when ``invert`` (an odd number of quarter-wave
    transformers).
    """

    var: str  # inset depth variable
    length_var: str  # patch length variable, for the cavity model
    lo_frac: float = 0.02  # bounds as fractions of the patch length
    hi_frac: float = 0.45
    z0: float = Z0_OHM
    scale: float = 1.0
    invert: bool = False

    def element_r(self, r_in: float) -> float:
        return self.scale / r_in if self.invert else self.scale * r_in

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
class Refine:
    """A variable stepped after frequency and match are on target, to maximise ``metric``."""

    var: str
    lo: float
    hi: float
    step: float  # absolute, or a fraction of the value when ``relative``
    min_step: float
    metric: Literal["bandwidth", "gain"]
    target: float | None = None  # stop with success once reached (% bandwidth or dBi)
    relative: bool = False
    eps: float = 0.0  # a change no larger than this is no improvement

    @property
    def unit(self) -> str:
        return "%" if self.metric == "bandwidth" else "dBi"


def inset_for(m: InsetMatch, values: Mapping[str, float], zin: complex | None) -> float | None:
    """Inset depth that brings the measured input resistance to ``m.z0``, from the cavity model
    R(y) = R_edge cos^2(pi y / L): the present depth and resistance give R_edge."""
    if zin is None or zin.real <= 0:
        return None
    y, length = values[m.var], values[m.length_var]
    c2 = math.cos(math.pi * y / length) ** 2
    if c2 < 1e-6:
        return None
    r_edge = m.element_r(zin.real) / c2
    if r_edge <= m.z0:
        return 0.0  # even the edge is below z0: as shallow as allowed
    return length / math.pi * math.acos(math.sqrt(m.z0 / r_edge))


@dataclass(frozen=True)
class Iteration:
    index: int
    values: dict[str, float]
    f_res_ghz: float  # the tuned dip: nearest f0 among the deepest (see PortResponse.dip_near)
    s11_min_db: float
    zin_ohm: complex | None  # at that dip
    f_steer_ghz: float = 0.0  # frequency the length is steered by (dip, or band centre)
    s11_f0_db: float = 0.0  # S11 at the design frequency
    metric: float | None = None  # the Refine figure of merit, when measured
    axial_ratio_db: float | None = None  # boresight axial ratio at f0 (circular polarisation)


@dataclass
class TuneResult:
    success: bool
    values: dict[str, float]
    response: PortResponse
    iterations: list[Iteration] = field(default_factory=list)
    message: str = ""
    measured: dict[str, float] = field(default_factory=dict)  # final figures not in the iterations (S21, ON state)
    checks: list[Check] = field(default_factory=list)  # the targets as judged; filled from the tuner's checks()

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
    goal: Literal["resonance", "band", "centre"] = "resonance"
    refine: Refine | None = None
    # The resonant length may move only within this range of its synthesized value. Closed-form
    # synthesis is never off by 25 %: a length that wants to leave the range is chasing a dip that
    # is not the antenna's own resonance (a feed line, a box mode).
    length_range: tuple[float, float] = (0.75, 1.33)

    @property
    def knobs(self) -> list[str]:
        """Every variable this tuner may change."""
        out = [self.length_var]
        if self.match is not None:
            out.append(self.match.var)
        if self.refine is not None:
            out.append(self.refine.var)
        return out

    def _ferr(self, it: Iteration) -> float:
        return (it.f_steer_ghz - self.f0_ghz) / self.f0_ghz

    def _s11(self, it: Iteration) -> float:
        """The S11 figure the goal judges: the dip depth, or the value at f0."""
        return it.s11_f0_db if self.goal == "band" else it.s11_min_db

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
        k = r.dip_near(self.f0_ghz)
        f_dip = r.dip_freq(k)
        steer = f_dip
        if self.goal in ("band", "centre"):
            band = r.band(-10.0, k)
            if band is not None:
                steer = 0.5 * (band[0] + band[1])
        return Iteration(i, dict(values), f_dip, float(r.s11_db[k]), r.zin_at(f_dip), steer, r.s11_at(self.f0_ghz))

    def _next_length(self, it: Iteration, history: list[Iteration]) -> float:
        """Scale by f/f0; once two solves bracket f0, interpolate between them instead. Clamped to
        ``length_range`` of the first solve's length."""
        lo, hi = (r * history[0].values[self.length_var] for r in self.length_range)
        return min(max(self._unclamped_length(it, history), lo), hi)

    def _unclamped_length(self, it: Iteration, history: list[Iteration]) -> float:
        length = it.values[self.length_var]
        ferr = self._ferr(it)
        others = {k: v for k, v in it.values.items() if k != self.length_var}
        for prev in reversed(history[:-1]):
            if any(prev.values.get(k) != v for k, v in others.items()):
                continue  # another knob has moved since: that solve is no guide
            p_err = self._ferr(prev)
            p_len = prev.values[self.length_var]
            if p_err * ferr < 0 and p_len != length and prev.f_steer_ghz != it.f_steer_ghz:
                guess = length + (self.f0_ghz - it.f_steer_ghz) * (p_len - length) / (prev.f_steer_ghz - it.f_steer_ghz)
                lo, hi = sorted((length, p_len))
                return min(max(guess, lo), hi)
        return max(self.min_length, length * it.f_steer_ghz / self.f0_ghz)

    # ------------------------------------------------------------------
    def _inset(self, m: InsetMatch, values: Mapping[str, float], zin: complex | None) -> float | None:
        return inset_for(m, values, zin)

    def _measure(self, ref: Refine, solver: Solver, r: PortResponse) -> float | None:
        f0 = self.f0_ghz
        if ref.metric == "bandwidth":
            band = r.band(-10.0, r.dip_near(f0))
            if band is None:
                return 0.0
            centre = 0.5 * (band[0] + band[1])
            return 100.0 * (band[1] - band[0]) / centre
        read = getattr(solver, "peak_gain_db", None)
        return read() if callable(read) else None

    def checks(self, result: TuneResult) -> list[Check]:
        if not result.iterations:
            return []
        it, f0 = result.iterations[-1], self.f0_ghz
        if self.goal == "band":
            out = [at_most(f"S11 at {f0:g} GHz", it.s11_f0_db, self.target_db)]
        else:
            name = "Band centre (−10 dB)" if self.goal == "centre" else "Resonance"
            out = [
                freq_check(name, it.f_steer_ghz, f0, self.freq_tol),
                at_most("S11 at resonance", it.s11_min_db, self.target_db),
            ]
        ref = self.refine
        if ref is not None:
            label = "Bandwidth (−10 dB)" if ref.metric == "bandwidth" else "Peak gain"
            if ref.target is not None:
                out.append(at_least(label, it.metric, ref.target, ref.unit))
            elif it.metric is not None:
                out.append(info(label, f"{num(it.metric)} {ref.unit}", "maximised"))
        return out

    def run(self, solver: Solver, start: Mapping[str, float]) -> TuneResult:
        values = dict(start)
        solver.set_variables(values)
        iterations: list[Iteration] = []
        step_dir, step_scale, fails = 1.0, 1.0, 0
        inset_damp = 1.0
        best: Iteration | None = None
        message = f"target not met in {self.max_iter} solves"
        response: PortResponse | None = None
        ref = self.refine
        on_target: list[Iteration] = []  # states with frequency and match met (refine only)
        ref_best: tuple[float, float] | None = None  # (value, metric)
        ref_dir, ref_scale = 1.0, 1.0
        ref_done = False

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
                {"resonance": "resonance", "band": "band centre", "centre": "band centre"}[self.goal],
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
                if ref is None:
                    return TuneResult(True, values, response, iterations, f"targets met after {i} solve(s)")
                m = self._measure(ref, solver, response)
                if m is None:
                    message = f"frequency and match on target; the {ref.metric} could not be read, so it was not tuned"
                    ref_done = True
                    break
                it = replace(it, metric=m)
                iterations[-1] = it
                on_target.append(it)
                log.info("%s %.2f %s with %s=%.4f", ref.metric, m, ref.unit, ref.var, values[ref.var])
                if ref.target is not None and m >= ref.target:
                    return TuneResult(
                        True,
                        values,
                        response,
                        iterations,
                        f"targets met after {i} solve(s), {ref.metric} {m:.2f} {ref.unit}",
                    )
                if ref_best is None or m > ref_best[1] + ref.eps:
                    ref_best = (values[ref.var], m)
                else:
                    ref_dir, ref_scale = -ref_dir, 0.5 * ref_scale
                if ref_scale * ref.step < ref.min_step:
                    message = f"the {ref.var} search for the best {ref.metric} has converged"
                    ref_done = True
                    break
                base = ref_best[0]
                move = ref_dir * ref_scale * ref.step
                x_new = min(max(base * (1 + move) if ref.relative else base + move, ref.lo), ref.hi)
                if abs(x_new - values[ref.var]) < 1e-4:
                    message = f"{ref.var} is at its limit and cannot move further"
                    ref_done = True
                    break
                values[ref.var] = x_new
                solver.set_variables({ref.var: x_new})
                best, step_dir, step_scale, fails, inset_damp = None, 1.0, 1.0, 0, 1.0
                log.info("next: %s=%.4f (for %s)", ref.var, x_new, ref.metric)
                continue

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
            if self.length_var in new and self.length_var not in changes:
                lo, hi = (r * iterations[0].values[self.length_var] for r in self.length_range)
                message = (
                    f"the dip nearest f0 asks for {self.length_var} outside {lo:.2f}-{hi:.2f} "
                    "(the plausible range around its synthesized value), so it is probably not this "
                    "antenna's own resonance; check the model and its S11 curve in HFSS"
                )
                break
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
        success = False
        if on_target:
            assert ref is not None
            chosen = max(on_target, key=lambda t: t.metric if t.metric is not None else -math.inf)
            success = ref_done and ref.target is None
            if ref_done and ref.target is not None:
                message += (
                    f"; best {ref.metric} {chosen.metric:.2f} {ref.unit} is below the {ref.target:g} {ref.unit} goal"
                )
        elif ref_done:  # on target, but the figure of merit could not be read
            return TuneResult(True, values, response, iterations, message)
        else:
            assert best is not None
            chosen = best
        if chosen.values != values:
            log.info("restoring the best settings (solve %d) and solving once more", chosen.index)
            values = dict(chosen.values)
            solver.set_variables(values)
            response = solver.solve()
            final = self._record(len(iterations) + 1, values, response)
            if ref is not None and on_target:
                final = replace(final, metric=self._measure(ref, solver, response))
            iterations.append(final)
        return TuneResult(success, values, response, iterations, message)
