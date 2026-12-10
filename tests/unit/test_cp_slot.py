"""CP-patch and slot tuners against physical fakes, and their models across the tuning ranges."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import numpy as np
import pytest

from antenna_studio import registry
from antenna_studio.constants import C_MM_GHZ, Z0_OHM
from antenna_studio.core import expr as ex
from antenna_studio.core.results import PortResponse
from antenna_studio.core.transmission_lines import deembed, eps_eff_ms, line_input_z, microstrip_z_ohm
from antenna_studio.tuning.polarisation import CpTuner, QuarterWaveFeed, cp_state
from antenna_studio.tuning.slot import SlotTuner

F = np.linspace(1.68, 3.12, 289)
REQ = {"f0": 2.4, "substrate": "FR4", "h": 1.6}


def _x(f: np.ndarray | float, fi: float, q: float) -> np.ndarray | float:
    return 2 * q * (f - fi) / fi


# ------------------------------------------------------------------ CP patch
def _field(x1: Any, x2: Any) -> tuple[Any, Any]:
    """Boresight field of two diagonal modes driven by a y-directed feed."""
    a, b = 0.5 / (1 + 1j * x1), 0.5 / (1 + 1j * x2)
    return a - b, a + b


@pytest.mark.parametrize(("x1", "x2"), [(-1.0, 1.0), (0.3, 1.8), (-2.0, 0.5), (1.5, -0.4)])
def test_cp_state_recovers_the_mode_detunings(x1: float, x2: float) -> None:
    st = cp_state(*_field(x1, x2))
    assert st.x1 == pytest.approx(x1)
    assert st.x2 == pytest.approx(x2)


def test_cp_state_axial_ratio_and_hand() -> None:
    st = cp_state(*_field(-1.0, 1.0))
    assert st.axial_ratio_db == pytest.approx(0.0, abs=1e-9)
    assert st.hand == "RHCP"
    assert cp_state(*_field(1.0, -1.0)).hand == "LHCP"
    lin = cp_state(1.0 + 0j, 0j)  # linear polarisation
    assert lin.axial_ratio_db >= 40
    assert lin.x1 is None  # one mode only: nothing to resolve


class FakeCp:
    """Two diagonal modes, each R/2 / (1 + j x_i) at the patch edge; the corner cut raises mode 1 as
    cut^2. The port sees the edge through the transformer and the 50 ohm lead."""

    def __init__(self, feed: QuarterWaveFeed, q: float = 30.0, l_res: float = 28.6, kappa: float = 1.3) -> None:
        self.feed, self.q, self.l_res, self.kappa = feed, q, l_res, kappa
        self.r_edge = 120.0  # 30 ohm at the CP point: the transformer has to move
        self.x_feed = 8.0  # and a little series reactance from the feed junction
        self.v: dict[str, float] = {}

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.v.update(values)

    def _modes(self) -> tuple[float, float]:
        f2 = 2.4 * self.l_res / self.v["patch_L"]
        return f2 * (1 + self.kappa * self.v["cut_r"] ** 2), f2

    def solve(self) -> PortResponse:
        f1, f2 = self._modes()
        fd = self.feed
        modes = 1 / (1 + 1j * _x(F, f1, self.q)) + 1 / (1 + 1j * _x(F, f2, self.q))
        ze = self.r_edge / 4 * modes + 1j * self.x_feed
        return PortResponse.from_zin(F, _through_network(fd, ze, F, self.v))

    def boresight_sweep(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        f1, f2 = self._modes()
        ex, ey = _field(_x(F, f1, self.q), _x(F, f2, self.q))
        return F, np.asarray(ex), np.asarray(ey)


def _cp() -> tuple[CpTuner, dict[str, float]]:
    a = registry.get("cp_patch")
    req = a.request(**REQ)
    model = a.model(req)
    tuner = a.tuner(req, model)
    assert isinstance(tuner, CpTuner)
    return tuner, {k: model.variable(k).value for k in tuner.knobs}


def test_cp_tuner_reaches_circular_polarisation_and_match() -> None:
    tuner, start = _cp()
    res = tuner.run(FakeCp(tuner.feed), start)
    assert res.success, res.message
    last = res.iterations[-1]
    assert last.axial_ratio_db is not None
    assert last.axial_ratio_db <= 3.0
    assert last.s11_f0_db <= -10.0
    assert res.values["t_w"] > start["t_w"]  # below 50 ohm: a wider, lower-impedance transformer
    assert res.values["cut_r"] != start["cut_r"]  # the split had to change
    assert res.solves <= 12


def test_cp_tuner_without_a_field_read_stops_and_says_so() -> None:
    class Blind(FakeCp):
        def boresight_sweep(self) -> None:  # type: ignore[override]
            return None

    tuner, start = _cp()
    res = tuner.run(Blind(tuner.feed), start)
    assert not res.success
    assert "boresight" in res.message


@pytest.mark.parametrize("cut_r", [0.04, 0.32])
@pytest.mark.parametrize("zt", [28.0, 120.0])
@pytest.mark.parametrize("l_scale", [0.85, 1.15])
def test_cp_cut_corners_stay_clear_of_the_feed(cut_r: float, zt: float, l_scale: float) -> None:
    tuner, _start = _cp()
    m = registry.get("cp_patch").model(**REQ)
    vals = m.values()
    vals["patch_L"] *= l_scale
    vals.update(cut_r=cut_r, **tuner.feed.quarter(zt, 2.4))
    assert vals["patch_L"] / 2 - cut_r * vals["patch_L"] > vals["t_w"] / 2 + 0.5
    assert vals["feed_len"] - vals["t_len"] >= 2.0  # a 50 ohm lead is left at the port
    pts = [(ex.evaluate(p[0], vals), ex.evaluate(p[1], vals)) for p in m.shape("Patch").points]
    area = 0.5 * abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1], strict=True)))
    assert area == pytest.approx(vals["patch_L"] ** 2 - (cut_r * vals["patch_L"]) ** 2)


def test_network_de_embedding_round_trips() -> None:
    tuner, _start = _cp()
    fd = tuner.feed
    net = fd.quarter(36.0, 2.4)
    assert microstrip_z_ohm(fd.er, fd.h_mm, net["t_w"]) == pytest.approx(36.0, rel=1e-6)
    ze = np.array([26 + 3j, 80 - 10j])
    f = np.array([2.4, 2.5])
    got = fd.edge_z(PortResponse.from_zin(f, _through_network(fd, ze, f, net)), net)
    assert got == pytest.approx(ze)


def _through_network(fd: QuarterWaveFeed, ze: Any, f: Any, v: Mapping[str, float]) -> Any:
    """Port impedance seen through the transformer and the lead."""
    ee50 = eps_eff_ms(fd.feed_w_mm / fd.h_mm, fd.er)
    w_t, t_len = v["t_w"], v["t_len"]
    z = line_input_z(ze, f, t_len, eps_eff_ms(w_t / fd.h_mm, fd.er), microstrip_z_ohm(fd.er, fd.h_mm, w_t))
    return line_input_z(z, f, fd.feed_len_mm - t_len, ee50, Z0_OHM)


# ------------------------------------------------------------------ slot
def test_deembedding_inverts_a_line() -> None:
    zl = np.array([30 - 20j, 75 + 40j, 50 + 0j])
    f = np.array([2.0, 2.4, 2.8])
    ee, length = 3.3, 37.0
    t = np.tan(2 * np.pi * f * math.sqrt(ee) / C_MM_GHZ * length)
    zin = Z0_OHM * (zl + 1j * Z0_OHM * t) / (Z0_OHM + 1j * zl * t)
    assert deembed(zin, f, length, ee) == pytest.approx(zl)


class FakeSlot:
    """Series load at the crossing: R_c cos^2(pi x / L) / (1 + j x_s) plus the open stub on the
    transformer line, seen through the transformer and the 50 ohm feed."""

    def __init__(self, tuner: SlotTuner, l_res: float = 51.0, r_c: float = 600.0, q: float = 6.0) -> None:
        self.t, self.l_res, self.r_c, self.q = tuner, l_res, r_c, q
        self.v: dict[str, float] = {}

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.v.update(values)

    def solve(self) -> PortResponse:
        v, tn = self.v, self.t
        fs = 2.4 * self.l_res / v["slot_L"]
        xf = tn.line(microstrip_z_ohm(tn.er, tn.h_mm, v["t_w"]))
        beta_t = 2 * np.pi * F * math.sqrt(xf.eps_eff) / C_MM_GHZ
        r = self.r_c * math.cos(math.pi * v["feed_x"] / v["slot_L"]) ** 2
        zc = r / (1 + 1j * _x(F, fs, self.q)) - 1j * xf.z / np.tan(beta_t * (v["stub_len"] + xf.open_ext_mm))
        z = line_input_z(zc, F, v["t_len"], xf.eps_eff, xf.z)
        zin = line_input_z(z, F, tn.feed_len_mm - v["t_len"], tn.line(Z0_OHM).eps_eff, Z0_OHM)
        return PortResponse.from_zin(F, zin)


def _slot() -> tuple[SlotTuner, dict[str, float], dict[str, float]]:
    a = registry.get("slot")
    req = a.request(**REQ)
    model = a.model(req)
    tuner = a.tuner(req, model)
    assert isinstance(tuner, SlotTuner)
    start = {k: model.variable(k).value for k in tuner.knobs}
    return tuner, start, model.values()


def test_slot_tuner_sets_length_offset_and_stub() -> None:
    tuner, start, vals = _slot()
    fake = FakeSlot(tuner)
    fake.set_variables({k: v for k, v in vals.items() if k not in start})
    res = tuner.run(fake, start)
    assert res.success, res.message
    assert res.values["slot_L"] > start["slot_L"]  # the fake resonates low: the slot must grow
    assert res.values["feed_x"] > start["feed_x"]  # too much resistance at the start offset: move out
    assert res.values["t_w"] < start["t_w"]  # the offset runs out: a thinner, higher-impedance transformer
    assert res.solves <= 10


@pytest.mark.parametrize("off_frac", [0.0, 0.35])
@pytest.mark.parametrize("l_scale", [0.75, 1.33])
def test_slot_feed_always_crosses_the_slot_on_the_board(off_frac: float, l_scale: float) -> None:
    tuner, _start, vals = _slot()
    vals["slot_L"] *= l_scale
    L = vals["slot_L"]
    x_max = min(tuner.offset_max * L, L / 2 - tuner.line(Z0_OHM).width_mm / 2 - 0.5)
    vals["feed_x"] = min(off_frac * L, x_max)
    m = registry.get("slot").model(**REQ)
    ground = m.shape("Ground")
    gx = [ex.evaluate(p[0], vals) for p in ground.points]
    sx = [ex.evaluate(p[0], vals) for p in ground.holes[0]]
    assert min(sx) <= -vals["feed_w"] / 2 and max(sx) >= vals["feed_w"] / 2  # the feed crosses the slot
    assert min(gx) < min(sx) - 10 and max(gx) > max(sx) + 10  # the slot sits inside the board
    longest = max(tuner.stub_range[1] * 4 * tuner.line(z).quarter_mm for z in tuner.zt_range)
    assert longest < vals["sub_top"]  # the longest stub stays on the board
    shortest_lead = vals["feed_len"] - max(tuner.line(z).quarter_mm for z in tuner.zt_range)
    assert shortest_lead > 5.0  # a 50 ohm lead is left before the longest transformer
