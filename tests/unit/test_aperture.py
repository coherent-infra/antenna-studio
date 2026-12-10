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
    """S11 minimum at 2.4 GHz x (1.1 / size); match best at a 5 mm first turn; AR best at pitch 1.1."""

    def __init__(self) -> None:
        self.v: dict[str, float] = {}

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.v.update(values)

    def solve(self) -> PortResponse:
        f = np.linspace(1.8, 3.0, 121)
        fm = 2.4 * 1.1 / self.v["hx_s"]
        depth = -18.0 + 2.0 * abs(self.v["hx_gap"] - 5.0)
        return PortResponse(f, depth + 6 * ((f - fm) / 0.3) ** 2)

    def boresight_sweep(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Elliptical field with axial ratio ``ar`` (linear): E = x + j y / ar."""
        f = np.linspace(1.8, 3.0, 121)
        ar = 1.0 + 20 * (self.v["hx_p"] - 1.1) ** 2
        return f, np.ones_like(f, dtype=complex), 1j * np.ones_like(f) / ar


def test_helix_tunes_size_match_and_axial_ratio() -> None:
    a = registry.get("helix")
    req = a.request(f0=2.4)
    model = a.model(req)
    assert any(isinstance(s, WirePath) for s in model.shapes)
    assert model.plan.sweep_fields
    tuner = a.tuner(req, model)
    assert isinstance(tuner, HelixTuner)
    res = tuner.run(FakeHelix(), {k: model.variable(k).value for k in tuner.knobs})
    assert res.success, res.message
    assert res.values["hx_s"] == pytest.approx(1.1, rel=0.06)


def test_lpda_scales_from_a_fixed_apex() -> None:
    a = registry.get("lpda")
    req = a.request(f0=1.0)
    model = a.model(req)
    assert isinstance(a.tuner(req, model), ShapeTuner)
    lo, hi = model.bounds()
    lo2, hi2 = model.bounds(lp_s=1.2)
    assert hi[2] == hi2[2] == pytest.approx(0.0)  # the apex and port stay at z = 0
    assert lo2[2] == pytest.approx(1.2 * lo[2], rel=1e-3)
