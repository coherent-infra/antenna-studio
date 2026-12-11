"""Band metrics and the wideband shape tuner (Vivaldi) against a fake with a size-set cutoff."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pytest

from antenna_studio import registry
from antenna_studio.core.errors import SolverError
from antenna_studio.core.results import PortResponse
from antenna_studio.tuning.notch import NotchTuner, notch_peak
from antenna_studio.tuning.wideband import ShapeTuner, band_metrics

F = np.linspace(1.68, 7.92, 313)


def _curve(fc: float, level: float) -> np.ndarray:
    """-2 dB below the cutoff fc, ``level`` dB above it, with a smooth step."""
    return level + (-2.0 - level) / (1 + np.exp((F - fc) / 0.08))


def test_band_metrics_on_a_clean_band() -> None:
    m = band_metrics(PortResponse(F, _curve(2.3, -14.0)), 2.4, 3.0)
    assert m.f_low == pytest.approx(2.36, abs=0.03)  # -10 dB is a little above the step's midpoint
    assert m.coverage_pct == pytest.approx(100.0)
    assert m.worst_db < -10
    assert m.excess_db < 0.5  # only the ramp just above f0 rises over -12 dB


def test_band_metrics_estimate_the_edge_without_a_band() -> None:
    m = band_metrics(PortResponse(F, _curve(3.0, -9.0)), 2.4, 3.0)
    assert m.f_low is None
    assert m.edge_estimate is not None
    assert 2.9 < m.edge_estimate < 3.2  # the -8 dB crossing stands in for the edge
    assert m.coverage_pct == 0.0


def test_a_narrow_notch_does_not_split_the_band() -> None:
    s = _curve(2.3, -14.0)
    s[150] = -9.0  # one sample above -10 dB
    m = band_metrics(PortResponse(F, s), 2.4, 3.0)
    assert m.f_low == pytest.approx(2.36, abs=0.03)
    assert m.f_high is not None
    assert m.f_high > 7.0


class FakeVivaldi:
    """Cutoff 2.6 GHz / scale; in-band level set by how far the shape is from its best."""

    def __init__(self) -> None:
        self.v: dict[str, float] = {}

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.v.update(values)

    def solve(self) -> PortResponse:
        v = self.v
        level = -14.0 + 40 * ((v["rn"] - 8.0) / 6) ** 2 + 8 * (v["vk"] - 1.3) ** 2 + 20 * (v["rin"] - 0.6) ** 2
        return PortResponse(F, _curve(2.6 / v["viv_s"], level))


def test_shape_tuner_reaches_the_band() -> None:
    a = registry.get("vivaldi")
    req = a.request(f0=2.4, substrate="FR4", h=1.6)
    model = a.model(req)
    tuner = a.tuner(req, model)
    assert isinstance(tuner, ShapeTuner)
    start = {k: model.variable(k).value for k in tuner.knobs}
    res = tuner.run(FakeVivaldi(), start)
    assert res.success, res.message
    assert res.values["viv_s"] > 1.05  # the cutoff had to come down from 2.6 GHz
    assert res.values["rn"] > start["rn"]
    assert res.solves <= tuner.max_iter + 1


class MeshLimitedVivaldi(FakeVivaldi):
    """As FakeVivaldi, but a long taper on a large board is over the mesh limit."""

    def solve(self) -> PortResponse:
        if self.v["viv_s"] > 1.1 and self.v["vk"] > 1.1:
            raise SolverError("Mesh size is greater than the limit for simulation")
        return super().solve()


def test_a_failed_trial_solve_is_a_rejected_move() -> None:
    a = registry.get("vivaldi")
    req = a.request(f0=2.4, substrate="FR4", h=1.6)
    model = a.model(req)
    tuner = a.tuner(req, model)
    start = {k: model.variable(k).value for k in tuner.knobs}
    res = tuner.run(MeshLimitedVivaldi(), start)  # must not raise
    v = res.values
    assert not (v["viv_s"] > 1.1 and v["vk"] > 1.1)  # the result is a state that solved
    assert res.solves > 5  # it went on tuning after the refused solves


class FakeBsfa:
    """Matched UWB (-15 dB) with a notch where the strips are a half wave: f = K / (Ls + 2.6)."""

    def __init__(self) -> None:
        self.v: dict[str, float] = {}

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.v.update(values)

    def solve(self) -> PortResponse:
        f = np.linspace(3.0, 8.3, 241)
        fn = 5.5 * (14.9 + 2.6) / (self.v["Ls"] + 2.6)  # the true strip is 14.9 mm for 5.5 GHz
        s = -15.0 + 13.0 / (1 + ((f - fn) / 0.15) ** 2)
        return PortResponse(f, s)


def test_notch_tuner_centres_the_notch() -> None:
    a = registry.get("bsfa")
    req = a.request(f0=5.5, substrate="FR4", h=1.6, f_start_ghz=3.1)
    model = a.model(req)
    tuner = a.tuner(req, model)
    assert isinstance(tuner, NotchTuner)
    res = tuner.run(FakeBsfa(), {"Ls": model.variable("Ls").value})
    assert res.success, res.message
    assert res.values["Ls"] == pytest.approx(14.9, abs=0.15)
    assert res.solves <= 4


def test_notch_peak_is_refined_between_samples() -> None:
    f = np.linspace(4.0, 7.0, 31)  # 0.1 GHz steps
    s = -15.0 + 13.0 / (1 + ((f - 5.53) / 0.15) ** 2)
    fp, sp = notch_peak(PortResponse(f, s), 5.5)
    assert fp == pytest.approx(5.53, abs=0.01)
    assert sp > -2.5


def test_bsfa_band_start_defaults_below_the_notch() -> None:
    a = registry.get("bsfa")
    m = a.model(f0=5.5, substrate="FR4", h=1.6)
    assert m.plan.sweep_start_ghz == pytest.approx(3.1, abs=0.01)


class MismatchedBsfa(FakeBsfa):
    """The notch moves as before, but the band around it is not matched (-5 dB)."""

    def solve(self) -> PortResponse:
        r = super().solve()
        return PortResponse(r.f_ghz, r.s11_db + 10.0)


def test_notch_tuner_needs_a_matched_band() -> None:
    a = registry.get("bsfa")
    req = a.request(f0=5.5, substrate="FR4", h=1.6, f_start_ghz=3.1)
    model = a.model(req)
    res = a.tuner(req, model).run(MismatchedBsfa(), {"Ls": model.variable("Ls").value})
    assert not res.success
    assert "not matched" in res.message
