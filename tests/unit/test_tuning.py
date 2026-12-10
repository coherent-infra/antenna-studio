"""Tuners against fake solvers whose physics is known exactly."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import replace

import numpy as np
import pytest

from antenna_studio import registry
from antenna_studio.core.results import PortResponse, to_ghz_array
from antenna_studio.solver.base import Solver
from antenna_studio.tuning import InsetMatch, Refine, ResonanceTuner, StepMatch


# ------------------------------------------------------------------ responses
def test_frequency_units_are_read_not_guessed() -> None:
    assert to_ghz_array([2.4e9], "Hz")[0] == pytest.approx(2.4)
    assert to_ghz_array([2400], "MHz")[0] == pytest.approx(2.4)
    assert to_ghz_array([2.4], "GHz")[0] == pytest.approx(2.4)
    with pytest.raises(ValueError, match="unknown frequency unit"):
        to_ghz_array([1], "furlongs")


def test_resonance_is_refined_between_samples() -> None:
    f = np.linspace(2.0, 3.0, 11)
    s = -20 + 50 * (f - 2.43) ** 2  # parabola: the vertex is found exactly
    r = PortResponse(f, s)
    assert r.f_res_ghz == pytest.approx(2.43)
    assert r.s11_at(2.45) == pytest.approx((s[4] + s[5]) / 2)  # linear between samples


def test_band_edges_are_interpolated() -> None:
    f = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    s = np.array([-5.0, -15.0, -25.0, -15.0, -5.0])
    assert PortResponse(f, s).band(-10) == pytest.approx((1.5, 4.5))
    assert PortResponse(f, s + 20).band(-10) is None
    edge = PortResponse(f, np.array([-12.0, -15.0, -9.0, -5.0, -5.0]))
    assert edge.band(-10)[0] == 1.0  # touches the sweep start


def test_response_from_impedance() -> None:
    r = PortResponse.from_zin([1.0, 2.0], [50 + 0j, 150 + 0j])
    assert r.s11_db[0] < -200
    assert r.s11_db[1] == pytest.approx(20 * math.log10(0.5))
    assert r.zin_at(1.5) == pytest.approx(100 + 0j)
    with pytest.raises(ValueError, match="same length"):
        PortResponse(np.array([1.0]), np.array([1.0]))


# ------------------------------------------------------------------ fake patch
class FakePatch:
    """A patch whose true resonant length and edge resistance differ from the closed form.

    Resonance scales as 1/L; the input impedance is a parallel resonance whose peak resistance
    follows the cavity model R_edge cos^2(pi y / L).
    """

    def __init__(self, f0: float, l_true: float, r_edge: float, q: float = 35.0) -> None:
        self.f0, self.l_true, self.r_edge, self.q = f0, l_true, r_edge, q
        self.values: dict[str, float] = {}
        self.solves = 0
        self.f = np.linspace(0.7 * f0, 1.3 * f0, 241)

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.values.update(values)

    def solve(self) -> PortResponse:
        self.solves += 1
        length, y = self.values["patch_L"], self.values["inset_y"]
        fr = self.f0 * self.l_true / length
        r = self.r_edge * math.cos(math.pi * y / length) ** 2
        z = r / (1 + 1j * self.q * (self.f / fr - fr / self.f))
        return PortResponse.from_zin(self.f, z)


def _patch_start() -> tuple[ResonanceTuner, dict[str, float]]:
    patch = registry.get("patch")
    req = patch.request(f0=2.4, substrate="FR4", h=1.6)
    model = patch.model(req)
    tuner = patch.tuner(req, model)
    return tuner, {"patch_L": model.values()["patch_L"], "inset_y": model.values()["inset_y"]}


def test_fake_patch_is_a_solver() -> None:
    assert isinstance(FakePatch(2.4, 29.0, 250.0), Solver)


def test_patch_tuner_converges_from_wrong_length_and_wrong_edge_resistance() -> None:
    tuner, start = _patch_start()
    fake = FakePatch(2.4, l_true=0.96 * start["patch_L"], r_edge=320.0)
    res = tuner.run(fake, start)
    assert res.success, res.message
    assert abs(res.response.f_res_ghz - 2.4) / 2.4 <= tuner.freq_tol
    assert res.response.s11_min_db <= -15
    assert res.solves <= 5  # the original needed up to 12 solves of blind stepping
    assert res.values["patch_L"] == pytest.approx(0.96 * start["patch_L"], rel=0.01)


@pytest.mark.parametrize("r_edge", [80.0, 150.0, 600.0])
def test_inset_is_solved_from_measured_resistance(r_edge: float) -> None:
    tuner, start = _patch_start()
    fake = FakePatch(2.4, l_true=start["patch_L"], r_edge=r_edge)
    res = tuner.run(fake, start)
    assert res.success, res.message
    length, y = res.values["patch_L"], res.values["inset_y"]
    assert r_edge * math.cos(math.pi * y / length) ** 2 == pytest.approx(50, rel=0.4)


def test_unmatchable_patch_restores_best_and_reports() -> None:
    tuner, start = _patch_start()
    fake = FakePatch(2.4, l_true=start["patch_L"], r_edge=20.0)  # below 50 ohm at every inset
    res = tuner.run(fake, start)
    assert not res.success
    assert "limit" in res.message
    lo, _ = tuner.match.bounds(res.values) if tuner.match else (0, 0)
    assert res.values["inset_y"] == pytest.approx(lo)
    assert res.iterations[-1].values == res.values


def test_no_match_knob_stops_when_on_frequency() -> None:
    fake = FakePatch(2.4, l_true=30.0, r_edge=500.0)  # stays mismatched: nothing can fix it
    tuner = ResonanceTuner(f0_ghz=2.4, length_var="patch_L", target_db=-15)
    res = tuner.run(fake, {"patch_L": 31.0, "inset_y": 3.0})
    assert not res.success
    assert "no matching knob" in res.message
    assert abs(res.response.f_res_ghz - 2.4) / 2.4 <= tuner.freq_tol


class FakeYagi:
    """Resonance fixed by the driven length; the match is best at reflector spacing 0.2 lambda."""

    def __init__(self) -> None:
        self.values: dict[str, float] = {}
        self.f = np.linspace(2.0, 2.8, 161)

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.values.update(values)

    def solve(self) -> PortResponse:
        fr = 2.4 * 58.0 / self.values["L"]
        r = 50 * math.exp((self.values["s"] - 25.0) / 12.0)  # 50 ohm at s = 25 mm
        z = r / (1 + 1j * 15 * (self.f / fr - fr / self.f))
        return PortResponse.from_zin(self.f, z)


def test_step_match_finds_the_better_side() -> None:
    tuner = ResonanceTuner(2.4, "L", StepMatch("s", lo=5, hi=60, step=6.0), target_db=-12, max_iter=20)
    res = tuner.run(FakeYagi(), {"L": 58.0, "s": 40.0})
    assert res.success, res.message
    assert 15 < res.values["s"] < 35


def test_step_match_respects_bounds() -> None:
    m = StepMatch("s", lo=30, hi=60, step=20.0)
    tuner = ResonanceTuner(2.4, "L", m, target_db=-40, max_iter=6)
    res = tuner.run(FakeYagi(), {"L": 58.0, "s": 40.0})
    assert all(30 <= it.values["s"] <= 60 for it in res.iterations)


def test_inset_bounds_follow_length() -> None:
    m = InsetMatch("y", "L", lo_frac=0.1, hi_frac=0.4)
    assert m.bounds({"L": 20.0}) == (2.0, 8.0)


# ------------------------------------------------------------------ wideband and oscillation
class FakeWideband:
    """A printed-monopole-like response: a broad -10 dB band centred on fc = 2.4 * L0 / L, with two
    notches whose relative depth flips as L changes, so the deepest dip jumps from side to side."""

    def __init__(self, l0: float = 20.0) -> None:
        self.l0 = l0
        self.values: dict[str, float] = {}
        self.f = np.linspace(1.6, 3.2, 161)

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.values.update(values)

    def solve(self) -> PortResponse:
        length = self.values["L"]
        fc = 2.4 * self.l0 / length
        base = np.minimum(-0.5, -14 + 60 * ((self.f - fc) / fc) ** 2)
        flip = 6 * math.sin(7 * length)
        n1 = (-8 - flip) * np.exp(-(((self.f - 0.88 * fc) / 0.03) ** 2))
        n2 = (-8 + flip) * np.exp(-(((self.f - 1.15 * fc) / 0.03) ** 2))
        return PortResponse(self.f, base + n1 + n2)


def test_band_goal_tunes_a_wideband_antenna() -> None:
    tuner = ResonanceTuner(2.4, "L", target_db=-12, goal="band")
    res = tuner.run(FakeWideband(), {"L": 24.0})
    assert res.success, res.message
    assert res.response.s11_at(2.4) <= -12
    assert res.solves <= 4


class FakeSteep:
    """Resonance that moves as 1/L^3: scaling L by f/f0 overshoots further every time."""

    def __init__(self) -> None:
        self.values: dict[str, float] = {}
        self.f = np.linspace(0.5, 6.0, 1101)

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.values.update(values)

    def solve(self) -> PortResponse:
        fr = 2.4 * (30.0 / self.values["L"]) ** 3
        z = 50 / (1 + 1j * 30 * (self.f / fr - fr / self.f))
        return PortResponse.from_zin(self.f, z)


def test_secant_stops_length_oscillation() -> None:
    tuner = ResonanceTuner(2.4, "L", target_db=-15, max_iter=12)
    res = tuner.run(FakeSteep(), {"L": 33.0})
    assert res.success, res.message
    assert res.values["L"] == pytest.approx(30.0, rel=0.01)
    lengths = [it.values["L"] for it in res.iterations]
    assert max(lengths) <= 33.0 + 1e-9  # once bracketed, it never leaves the bracket


# ------------------------------------------------------------------ refine stage
class FakeEbg(FakePatch):
    """A patch whose frame gap shifts resonance a little and sets the peak gain (best at 1.3 g0)."""

    def __init__(self, g0: float, **kw: float) -> None:
        super().__init__(2.4, **kw)
        self.g0 = g0
        self.gain_reads = 0

    def solve(self) -> PortResponse:
        shift = 1 + 0.01 * (self.values["ebg_g"] - self.g0) / self.g0
        self.f0 *= shift
        try:
            return super().solve()
        finally:
            self.f0 /= shift

    def peak_gain_db(self) -> float | None:
        self.gain_reads += 1
        return 8.0 - 3.0 * ((self.values["ebg_g"] - 1.3 * self.g0) / self.g0) ** 2


def _start(key: str, **extra: float) -> tuple[ResonanceTuner, dict[str, float]]:
    a = registry.get(key)
    req = a.request(f0=2.4, substrate="FR4", h=1.6)
    model = a.model(req)
    tuner = a.tuner(req, model)
    return tuner, {k: model.values()[k] for k in tuner.knobs}


def test_gain_refine_moves_the_gap_towards_more_gain() -> None:
    tuner, start = _start("ebg_patch")
    g0 = start["ebg_g"]
    fake = FakeEbg(g0, l_true=0.97 * start["patch_L"], r_edge=240.0)
    res = tuner.run(fake, start)
    assert res.success, res.message
    assert res.values["ebg_g"] > g0
    on_target = [it for it in res.iterations if it.metric is not None]
    assert res.iterations[-1].metric == max(it.metric for it in on_target)  # type: ignore[type-var]
    assert abs(res.response.f_res_ghz - 2.4) / 2.4 <= tuner.freq_tol
    assert res.response.s11_min_db <= tuner.target_db


def test_unreadable_gain_ends_on_target_without_refining() -> None:
    tuner, start = _start("ebg_patch")
    fake = FakeEbg(start["ebg_g"], l_true=start["patch_L"], r_edge=240.0)
    fake.peak_gain_db = lambda: None  # type: ignore[method-assign]
    res = tuner.run(fake, start)
    assert res.success
    assert "could not be read" in res.message
    assert res.values["ebg_g"] == start["ebg_g"]


class FakeUslot(FakePatch):
    """Longer slot arms lower the Q (wider band) down to ``q_min`` at u_r = 0.5."""

    def __init__(self, q_min: float, **kw: float) -> None:
        super().__init__(2.4, **kw)
        self.q_min = q_min

    def solve(self) -> PortResponse:
        self.q = self.q_min + 60 * (self.values["u_r"] - 0.5) ** 2
        return super().solve()


def _bandwidth_tuner() -> tuple[ResonanceTuner, dict[str, float]]:
    tuner, start = _patch_start()
    tuner = replace(
        tuner,
        freq_tol=0.02,
        max_iter=14,
        goal="centre",
        refine=Refine("u_r", 0.25, 0.60, step=0.06, min_step=0.012, metric="bandwidth", target=8.0),
    )
    return tuner, {**start, "u_r": 0.45}


def test_bandwidth_refine_reaches_the_goal() -> None:
    tuner, start = _bandwidth_tuner()
    start["u_r"] = 0.25
    res = tuner.run(FakeUslot(6.0, l_true=start["patch_L"], r_edge=200.0), start)
    assert res.success, res.message
    assert res.values["u_r"] > 0.25
    assert res.iterations[-1].metric is not None and res.iterations[-1].metric >= 8.0


def test_bandwidth_refine_reports_a_goal_out_of_reach() -> None:
    tuner, start = _bandwidth_tuner()
    res = tuner.run(FakeUslot(14.0, l_true=start["patch_L"], r_edge=200.0), start)
    assert not res.success
    assert "below the 8" in res.message
    best = max(it.metric for it in res.iterations[:-1] if it.metric is not None)
    assert res.iterations[-1].metric == pytest.approx(best, abs=1e-6)


def test_a_slightly_deeper_dip_far_away_is_not_chased() -> None:
    f = np.linspace(1.6, 3.2, 321)
    s = np.minimum(-8.0 * np.exp(-(((f - 2.39) / 0.03) ** 2)), -8.3 * np.exp(-(((f - 3.1) / 0.03) ** 2)))
    r = PortResponse(f, s)
    assert r.f_res_ghz == pytest.approx(3.1, abs=0.01)  # the global minimum
    assert r.dip_freq(r.dip_near(2.4)) == pytest.approx(2.39, abs=0.01)  # the one tuned
    assert r.dip_freq(r.dip_near(2.4, within_db=0.1)) == pytest.approx(3.1, abs=0.01)  # much deeper wins


class FakeNetworkPatch(FakePatch):
    """A patch plus a feed-network notch at 3.1 GHz that is a little deeper than the patch dip."""

    def solve(self) -> PortResponse:
        r = super().solve()
        depth = float(np.min(r.s11_db)) - 1.0  # always 1 dB deeper than the patch dip
        notch = depth * np.exp(-(((r.f_ghz - 3.1) / 0.02) ** 2))
        return PortResponse(r.f_ghz, np.minimum(r.s11_db, notch), r.zin)


def test_tuner_follows_the_dip_near_f0() -> None:
    tuner, start = _patch_start()
    fake = FakeNetworkPatch(2.4, l_true=start["patch_L"] * 0.99, r_edge=60.0)
    fake.f = np.linspace(1.6, 3.2, 321)
    res = tuner.run(fake, start)
    lengths = [it.values["patch_L"] for it in res.iterations]
    assert max(lengths) < 1.05 * start["patch_L"]  # never thrown towards the 3.1 GHz notch
    assert abs(res.iterations[-1].f_res_ghz - 2.4) / 2.4 <= 0.01


class FakeArray(FakePatch):
    """N identical patches behind the corporate feed: half-wave 50 ohm branches and 70.7 ohm
    quarter-wave transformers (1x2: Z_in = 2500 / Z_el; 1x4: Z_in = Z_el)."""

    def __init__(self, n: int, **kw: float) -> None:
        super().__init__(2.4, **kw)
        self.n = n

    def solve(self) -> PortResponse:
        z_el = super().solve().zin
        assert z_el is not None
        z_in = 2500 / z_el if self.n == 2 else z_el
        return PortResponse.from_zin(self.f, z_in)


@pytest.mark.parametrize("n", [2, 4])
def test_array_inset_is_solved_through_the_feed_network(n: int) -> None:
    a = registry.get("patch_array")
    req = a.request(f0=2.4, substrate="FR4", h=1.6, n_elements=n)
    model = a.model(req)
    tuner = a.tuner(req, model)
    start = {k: model.values()[k] for k in tuner.knobs}
    res = tuner.run(FakeArray(n, l_true=0.97 * start["patch_L"], r_edge=240.0), start)
    assert res.success, res.message
    assert res.solves <= 5


def test_sweep_edge_is_not_a_dip() -> None:
    f = np.linspace(1.68, 3.12, 145)
    s = -20.0 + 10.0 * (f - 1.68) - 6.0 * np.exp(-(((f - 2.45) / 0.04) ** 2))  # deepest at the low edge
    r = PortResponse(f, s)
    assert r.i_min == 0
    assert r.dip_freq(r.dip_near(2.4)) == pytest.approx(2.45, abs=0.01)
    assert PortResponse(f, -f).dip_near(2.4) == f.size - 1  # no inner dip: the edge is all there is


class FakeFeedResonance(FakePatch):
    """A badly matched patch plus a deep feed-line notch at 1.75 GHz that moves with the length:
    bringing it to 2.4 GHz needs 0.73 of the patch length, outside the plausible range."""

    def solve(self) -> PortResponse:
        r = super().solve()
        f_line = 1.75 * self.l_true / self.values["patch_L"]
        notch = -20.0 * np.exp(-(((r.f_ghz - f_line) / 0.02) ** 2))
        return PortResponse(r.f_ghz, np.minimum(np.maximum(r.s11_db, -4.0), notch), r.zin)


def test_length_never_leaves_its_plausible_range() -> None:
    tuner, start = _patch_start()
    res = tuner.run(FakeFeedResonance(2.4, l_true=start["patch_L"], r_edge=5.0), start)
    lengths = [it.values["patch_L"] for it in res.iterations]
    assert min(lengths) >= 0.75 * start["patch_L"] - 1e-9
    assert not res.success
    assert "plausible range" in res.message


def test_a_shallow_ripple_near_f0_is_not_taken_for_the_resonance() -> None:
    # printed Yagi in HFSS: the driven element dips to -7.4 dB at 1.98 GHz, and a -4.7 dB ripple
    # sits at 2.43 GHz. The ripple is nearer f0 but is not a resonance.
    f = np.linspace(1.68, 3.12, 145)
    s = np.minimum(-2.0 - 5.4 * np.exp(-(((f - 1.98) / 0.06) ** 2)), -2.0 - 2.7 * np.exp(-(((f - 2.43) / 0.03) ** 2)))
    r = PortResponse(f, s)
    assert r.dip_freq(r.dip_near(2.4)) == pytest.approx(1.98, abs=0.01)
