"""Horn, helix and LPDA: models and tuners against fakes."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pytest

from antenna_studio import registry
from antenna_studio.core.geometry import WavePort, WirePath
from antenna_studio.core.results import PortResponse
from antenna_studio.tuning.aperture import HelixTuner, HornTuner
from antenna_studio.tuning.wideband import ShapeTuner


class FakeHorn:
    """Gain follows the aperture area, 1.2 dB below the closed form; S11 best at 1.3x the flare length."""

    def __init__(self, a1: float, b1: float, length: float) -> None:
        self.ref = (a1 * b1, length)
        self.v: dict[str, float] = {}

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.v.update(values)

    def peak_gain_db(self) -> float:
        return 15.0 - 1.2 + 10 * np.log10(self.v["hn_a1"] * self.v["hn_b1"] / self.ref[0])

    def solve(self) -> PortResponse:
        f = np.linspace(8.5, 11.5, 61)
        s = -12.0 - 30 * (1 - abs(self.v["hn_L"] / self.ref[1] - 1.3)) ** 8
        return PortResponse(f, np.full_like(f, s) + 0.01 * (f - 10) ** 2)


def test_horn_reaches_gain_and_match() -> None:
    a = registry.get("horn")
    req = a.request(f0=10)
    model = a.model(req)
    assert isinstance(model.ports[0], WavePort)
    tuner = a.tuner(req, model)
    assert isinstance(tuner, HornTuner)
    v = model.values()
    res = tuner.run(FakeHorn(v["hn_a1"], v["hn_b1"], v["hn_L"]), {k: v[k] for k in tuner.knobs})
    assert res.success, res.message
    assert res.values["hn_a1"] > v["hn_a1"]  # a larger aperture for the missing 1.2 dB


class FakeHelix:
    """S11 minimum at 2.4 GHz x (1.1 / size); match best at a 7 mm matching strip; AR best at pitch 1.1."""

    def __init__(self) -> None:
        self.v: dict[str, float] = {}

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.v.update(values)

    def solve(self) -> PortResponse:
        f = np.linspace(1.8, 3.0, 121)
        fm = 2.4 * 1.1 / self.v["hx_s"]
        depth = -18.0 + 2.0 * abs(self.v["mt_w"] - 7.0)
        return PortResponse(f, depth + 6 * ((f - fm) / 0.3) ** 2)

    def boresight_sweep(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Elliptical field with axial ratio ``ar`` (linear): E = x + j y / ar."""
        f = np.linspace(1.8, 3.0, 121)
        ar = 1.0 + 20 * (self.v["hx_p"] - 1.1) ** 2
        return f, np.ones_like(f, dtype=complex), 1j * np.ones_like(f) / ar


def test_helix_tunes_match_and_axial_ratio_at_f0() -> None:
    a = registry.get("helix")
    req = a.request(f0=2.4)
    model = a.model(req)
    assert any(isinstance(s, WirePath) for s in model.shapes)
    assert model.plan.sweep_fields
    tuner = a.tuner(req, model)
    assert isinstance(tuner, HelixTuner)
    res = tuner.run(FakeHelix(), {k: model.variable(k).value for k in tuner.knobs})
    assert res.success, res.message
    assert res.values["hx_s"] == 1.0  # matched at f0 by the strip: the size stays as synthesized
    assert res.response.s11_at(2.4) <= -10.0
    assert [c.passed for c in tuner.checks(res)] == [True, True]


class NarrowHelix(FakeHelix):
    """A narrow band at 2.4 GHz x (1.1 / size) that the strip cannot reach: only the size can."""

    def solve(self) -> PortResponse:
        f = np.linspace(1.8, 3.0, 121)
        return PortResponse(f, -12.0 + 6 * ((f - 2.4 * 1.1 / self.v["hx_s"]) / 0.1) ** 2)


def test_helix_moves_its_size_only_when_strip_and_pitch_cannot_match() -> None:
    a = registry.get("helix")
    req = a.request(f0=2.4)
    model = a.model(req)
    tuner = a.tuner(req, model)
    res = tuner.run(NarrowHelix(), {k: model.variable(k).value for k in tuner.knobs})
    assert res.success, res.message
    assert 1.0 < res.values["hx_s"] <= 1.15


def test_lpda_scales_from_a_fixed_apex() -> None:
    a = registry.get("lpda")
    req = a.request(f0=1.0)
    model = a.model(req)
    assert isinstance(a.tuner(req, model), ShapeTuner)
    lo, hi = model.bounds()
    lo2, hi2 = model.bounds(lp_s=1.2)
    assert hi[2] == hi2[2] == pytest.approx(0.0)  # the apex and port stay at z = 0
    assert lo2[2] == pytest.approx(1.2 * lo[2], rel=1e-3)


def test_helix_matching_strip_is_a_quarter_wave_transformer() -> None:
    from antenna_studio.antennas.helix.synthesis import air_microstrip_ohm, synth_helix
    from antenna_studio.core.geometry import Polygon

    d = synth_helix(2.4, 6)
    assert d["match_ohm"] == pytest.approx((50 * 140) ** 0.5)  # C = λ: the helix is about 140 ohm
    assert air_microstrip_ohm(d["match_width_mm"] / d["match_height_mm"]) == pytest.approx(d["match_ohm"], rel=1e-6)
    a = registry.get("helix")
    model = a.model(a.request(f0=2.4))
    assert any(isinstance(s, Polygon) and s.name == "MatchStrip" for s in model.shapes)
    assert model.variable("mt_w").value == pytest.approx(d["match_width_mm"])
