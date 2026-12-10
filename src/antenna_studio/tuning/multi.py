"""Tuners for the patch variants with more than one target.

- ``IsolatedPairTuner`` (MIMO): resonance and match on port 1 (the pair is symmetric), then a
  check of the port-to-port coupling around f0. The spacing that sets the coupling moves the
  ports, so it is reported, not tuned.
- ``ConjugateTuner`` (rectenna): the patch's input impedance at f0 brought to the conjugate of the
  rectifier's, for the most power into it. The impedance locus Z(f) moves in frequency as 1/L, so
  the port sits at the end of a feed line, which transforms the patch impedance, so the tuner is
  model-free: a damped Newton step on (patch length, inset) with the Jacobian taken by finite
  differences once and refined by Broyden updates, inside a trust region.
- ``SwitchedTuner`` (reconfigurable patch): the OFF state is tuned for f0 (patch length and
  inset), the ON state for f_on (extension length), and both are checked again at the end.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np

from antenna_studio.core.results import PortResponse
from antenna_studio.solver.base import Solver
from antenna_studio.tuning.checks import Check, at_least, at_most, freq_check, info, ohms
from antenna_studio.tuning.resonance import Iteration, ResonanceTuner, TuneResult

log = logging.getLogger(__name__)


@dataclass
class IsolatedPairTuner:
    inner: ResonanceTuner
    isolation_db: float = -20.0  # worst S21 within +/- band of f0
    band: float = 0.03

    @property
    def knobs(self) -> list[str]:
        return self.inner.knobs

    @property
    def f0_ghz(self) -> float:
        return self.inner.f0_ghz

    @property
    def target_db(self) -> float:
        return self.inner.target_db

    def checks(self, result: TuneResult) -> list[Check]:
        out = self.inner.checks(result)
        worst = result.measured.get("s21_worst_db")
        out.append(at_most(f"Port coupling S21 within ±{100 * self.band:.0f} % of f0", worst, self.isolation_db))
        return out

    def run(self, solver: Solver, start: Mapping[str, float]) -> TuneResult:
        res = self.inner.run(solver, start)
        read = getattr(solver, "coupling_db", None)
        data = read() if read else None
        if data is None:
            return TuneResult(False, res.values, res.response, res.iterations, res.message + "; S21 could not be read")
        f, s21 = data
        f0 = self.inner.f0_ghz
        near = (f >= f0 * (1 - self.band)) & (f <= f0 * (1 + self.band))
        worst = float(np.max(s21[near])) if near.any() else float(np.interp(f0, f, s21))
        ok = res.success and worst <= self.isolation_db
        log.info("port coupling: worst S21 within +/-%.0f%% of f0 is %.1f dB", 100 * self.band, worst)
        msg = f"{res.message}; worst S21 near f0 {worst:.1f} dB (target {self.isolation_db:g} dB)"
        return TuneResult(ok, res.values, res.response, res.iterations, msg, measured={"s21_worst_db": worst})


def transfer_efficiency(z: complex, zl: complex) -> float:
    """Share of the available power a source of impedance z delivers into a load zl."""
    den = abs(z + zl) ** 2
    return 0.0 if den == 0 else 4 * z.real * zl.real / den


@dataclass
class ConjugateTuner:
    f0_ghz: float
    load_ohm: complex  # the rectifier's impedance; the port should present its conjugate
    length_var: str = "patch_L"
    inset_var: str = "inset_y"
    eta_target: float = 0.90
    max_iter: int = 14
    max_step: tuple[float, float] = (0.04, 0.08)  # largest move per step, as fractions of the patch length
    target_db: float = -10.0  # not used for success (the port is 50 ohm); kept for the summary

    @property
    def knobs(self) -> list[str]:
        return [self.length_var, self.inset_var]

    def checks(self, result: TuneResult) -> list[Check]:
        if not result.iterations:
            return []
        it = result.iterations[-1]
        eta = None if it.metric is None else 100 * it.metric
        out = [at_least("Power transfer to the rectifier", eta, 100 * self.eta_target, "%")]
        if it.zin_ohm is not None:
            target = f"{ohms(self.load_ohm.conjugate())} (conjugate of the rectifier)"
            out.append(info(f"Input impedance at {self.f0_ghz:g} GHz", ohms(it.zin_ohm), target))
        return out

    def run(self, solver: Solver, start: Mapping[str, float]) -> TuneResult:
        f0, zl = self.f0_ghz, self.load_ohm
        target = zl.conjugate()
        scale = abs(target)
        values = dict(start)
        solver.set_variables(values)
        iterations: list[Iteration] = []
        best: tuple[float, dict[str, float], PortResponse] | None = None

        def measure(tag: str) -> tuple[np.ndarray, float, PortResponse]:
            nonlocal best
            r = solver.solve()
            if r.zin is None:
                raise ValueError("the conjugate-match tuner needs the input impedance from the solver")
            z0 = complex(r.zin_at(f0) or 0j)
            eta = transfer_efficiency(z0, zl)
            k = r.dip_near(f0)
            iterations.append(
                Iteration(len(iterations) + 1, dict(values), r.dip_freq(k), float(r.s11_db[k]), z0, f0, r.s11_at(f0),
                          metric=eta)
            )  # fmt: skip
            log.info(
                "solve %d (%s): %s=%.3f, %s=%.3f -> Zin at f0 %.1f%+.1fj ohm (target %.1f%+.1fj), "
                "power transfer %.1f%%",
                len(iterations), tag, self.length_var, values[self.length_var], self.inset_var,
                values[self.inset_var], z0.real, z0.imag, target.real, target.imag, 100 * eta,
            )  # fmt: skip
            if best is None or eta > best[0]:
                best = (eta, dict(values), r)
            return np.array([(z0 - target).real, (z0 - target).imag]) / scale, eta, r

        def move(x: np.ndarray) -> None:
            length = x[0]
            x[1] = min(max(x[1], 0.02 * length), 0.45 * length)
            values[self.length_var], values[self.inset_var] = float(x[0]), float(x[1])
            solver.set_variables({self.length_var: values[self.length_var], self.inset_var: values[self.inset_var]})

        x = np.array([values[self.length_var], values[self.inset_var]])
        fx, eta, r = measure("start")
        if eta >= self.eta_target:
            return TuneResult(True, values, r, iterations, f"power transfer {100 * eta:.1f}% after 1 solve")
        # Jacobian by finite differences, once; Broyden updates after that
        jac = np.zeros((2, 2))
        for col, h in enumerate((0.01 * x[0], 0.04 * x[0])):
            xt = x.copy()
            xt[col] += h
            move(xt)
            ft, eta, r = measure(f"slope of {self.knobs[col]}")
            jac[:, col] = (ft - fx) / (xt[col] - x[col])
            if eta >= self.eta_target:
                return TuneResult(True, values, r, iterations, f"power transfer {100 * eta:.1f}%")
        move(x.copy())
        message = f"power transfer target not met in {self.max_iter} solves"
        radius = 1.0
        while len(iterations) < self.max_iter:
            try:
                dx = -np.linalg.solve(jac, fx)
            except np.linalg.LinAlgError:
                message = "the impedance does not respond to the patch length and inset independently"
                break
            lim = np.array(self.max_step) * x[0] * radius
            dx *= min(1.0, *(lim / np.maximum(np.abs(dx), 1e-12)))
            xn = x + dx
            move(xn)
            fn, eta, r = measure("step")
            if eta >= self.eta_target:
                return TuneResult(
                    True, values, r, iterations, f"power transfer {100 * eta:.1f}% after {len(iterations)} solves"
                )
            real_dx = xn - x
            if real_dx @ real_dx > 0:
                jac += np.outer(fn - fx - jac @ real_dx, real_dx) / (real_dx @ real_dx)
            if np.linalg.norm(fn) < np.linalg.norm(fx):
                x, fx, radius = xn, fn, min(radius * 1.5, 1.0)
            else:
                radius *= 0.5  # keep the better point and try a shorter step
                move(x.copy())
        assert best is not None
        eta, vals, r = best
        if vals != values:
            log.info("restoring the best settings and solving once more")
            values.update(vals)
            solver.set_variables(values)
            _, eta, r = measure("best")
        return TuneResult(False, values, r, iterations, f"{message}; best power transfer {100 * eta:.1f}%")


@dataclass
class SwitchedTuner:
    off: ResonanceTuner  # tunes the OFF state (patch length and inset) for f0
    f_on_ghz: float
    ext_var: str = "ext_L"
    state_var: str = "sw_R"
    r_off: float = 1.0e4
    r_on: float = 1.0
    freq_tol: float = 0.015
    target_db: float = -10.0
    ext_range: tuple[float, float] = (0.5, 40.0)  # mm
    fringe_mm: float = 0.0  # length not in the variables (both open ends)
    rounds: int = 3
    on_iter: int = 5
    _log: list[Iteration] = field(default_factory=list)

    @property
    def knobs(self) -> list[str]:
        return [*self.off.knobs, self.ext_var]

    @property
    def f0_ghz(self) -> float:
        return self.off.f0_ghz

    def _state(self, solver: Solver, on: bool) -> None:
        solver.set_variables({self.state_var: self.r_on if on else self.r_off})

    def _record(self, values: Mapping[str, float], r: PortResponse, f_t: float, tag: str) -> tuple[float, float]:
        k = r.dip_near(f_t)
        f, s = r.dip_freq(k), float(r.s11_db[k])
        self._log.append(
            Iteration(len(self._log) + 1, dict(values), f, s, r.zin_at(f) if r.zin is not None else None, f_t,
                      r.s11_at(f_t))
        )  # fmt: skip
        log.info("%s: resonance %.4f GHz (%+.2f%% from %.4g GHz), S11 there %.2f dB", tag, f, 100 * (f - f_t) / f_t,
                 f_t, s)  # fmt: skip
        return f, s

    def checks(self, result: TuneResult) -> list[Check]:
        m, f0, f_on = result.measured, self.off.f0_ghz, self.f_on_ghz
        if not {"f_off_ghz", "s11_off_db", "f_on_ghz", "s11_on_db"} <= m.keys():
            return []
        return [
            freq_check("Resonance, switch OFF", m["f_off_ghz"], f0, self.freq_tol),
            at_most("S11 at resonance, switch OFF", m["s11_off_db"], self.target_db),
            freq_check("Resonance, switch ON", m["f_on_ghz"], f_on, self.freq_tol),
            at_most("S11 at resonance, switch ON", m["s11_on_db"], self.target_db),
        ]

    def run(self, solver: Solver, start: Mapping[str, float]) -> TuneResult:
        f0, f_on = self.off.f0_ghz, self.f_on_ghz
        values = dict(start)
        solver.set_variables(values)
        self._log = []
        r_off = r_on = None
        f_off_m = f_on_m = s_off = s_on = float("nan")
        for rnd in range(1, self.rounds + 1):
            self._state(solver, on=False)
            res = self.off.run(solver, {k: values[k] for k in self.off.knobs})
            for it in res.iterations:
                self._log.append(Iteration(len(self._log) + 1, {**values, **it.values}, it.f_res_ghz, it.s11_min_db,
                                           it.zin_ohm, it.f_steer_ghz, it.s11_f0_db))  # fmt: skip
            values.update(res.values)
            r_off = res.response
            k = r_off.dip_near(f0)
            f_off_m, s_off = r_off.dip_freq(k), float(r_off.s11_db[k])

            self._state(solver, on=True)
            prev: tuple[float, float] | None = None
            for _ in range(self.on_iter):
                r_on = solver.solve()
                f_on_m, s_on = self._record(values, r_on, f_on, f"round {rnd}, switch ON")
                if abs(f_on_m - f_on) / f_on <= self.freq_tol:
                    break
                ext = values[self.ext_var]
                if prev is not None and abs(prev[1] - f_on_m) > 1e-6:  # secant on ext vs frequency
                    new = ext + (f_on - f_on_m) * (ext - prev[0]) / (f_on_m - prev[1])
                else:  # the ON patch is about half a guided wave: total length scales as 1/f
                    total = values[self.off.length_var] + ext + self.fringe_mm
                    new = total * f_on_m / f_on - (total - ext)
                new = min(max(new, self.ext_range[0]), self.ext_range[1])
                if abs(new - ext) < 1e-3:
                    break
                prev = (ext, f_on_m)
                values[self.ext_var] = new
                solver.set_variables({self.ext_var: new})

            self._state(solver, on=False)  # the extension also loads the OFF state through the switch
            r_off = solver.solve()
            f_off_m, s_off = self._record(values, r_off, f0, f"round {rnd}, switch OFF check")
            final = {"f_off_ghz": f_off_m, "s11_off_db": s_off, "f_on_ghz": f_on_m, "s11_on_db": s_on}
            off_ok = abs(f_off_m - f0) / f0 <= self.freq_tol and s_off <= self.target_db
            on_ok = abs(f_on_m - f_on) / f_on <= self.freq_tol and s_on <= self.target_db
            if off_ok and on_ok:
                msg = (f"both states on target after {len(self._log)} solve(s): OFF {f_off_m:.4f} GHz "
                       f"({s_off:.1f} dB), ON {f_on_m:.4f} GHz ({s_on:.1f} dB)")  # fmt: skip
                return TuneResult(True, values, r_off, self._log, msg, measured=final)
            if off_ok and abs(f_on_m - f_on) / f_on <= self.freq_tol:
                break  # frequencies are right; the ON match is not a tuning knob here
        assert r_off is not None
        msg = (f"targets not met: OFF {f_off_m:.4f} GHz ({s_off:.1f} dB, target {f0:g}), "
               f"ON {f_on_m:.4f} GHz ({s_on:.1f} dB, target {f_on:g})")  # fmt: skip
        return TuneResult(False, values, r_off, self._log, msg, measured=final)
