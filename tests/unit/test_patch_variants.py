"""MIMO, rectenna and reconfigurable patch: models and tuners against fakes."""

from __future__ import annotations

import math
from collections.abc import Mapping

import numpy as np
import pytest
from fakes import FakeHfss

from antenna_studio import registry
from antenna_studio.core.results import PortResponse
from antenna_studio.solver.aedt.render import render
from antenna_studio.tuning.multi import ConjugateTuner, IsolatedPairTuner, SwitchedTuner, transfer_efficiency

F = np.linspace(1.5, 3.2, 341)


def _resonator(f_res: float, r_peak: float, q: float = 25.0) -> np.ndarray:
    """Parallel RLC input impedance resonating at f_res (a patch near its resonance)."""
    return r_peak / (1 + 1j * q * (F / f_res - f_res / F))


class FakePatchSolver:
    """f_res = K / patch length; resistance R_edge cos^2(pi y / L)."""

    def __init__(self, length_var: str = "patch_L", k: float = 2.4 * 28.6, r_edge: float = 300.0) -> None:
        self.v: dict[str, float] = {}
        self.length_var, self.k, self.r_edge = length_var, k, r_edge

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.v.update(values)

    def zin(self) -> np.ndarray:
        length, y = self.v[self.length_var], self.v["inset_y"]
        return _resonator(self.k / length, self.r_edge * math.cos(math.pi * y / length) ** 2)

    def solve(self) -> PortResponse:
        return PortResponse.from_zin(F, self.zin())


class FakePair(FakePatchSolver):
    def __init__(self, s21_db: float) -> None:
        super().__init__()
        self.s21_db = s21_db

    def coupling_db(self) -> tuple[np.ndarray, np.ndarray]:
        return F, np.full_like(F, self.s21_db)


@pytest.mark.parametrize(("s21", "ok"), [(-24.0, True), (-14.0, False)])
def test_mimo_tunes_port_one_and_checks_the_coupling(s21: float, ok: bool) -> None:
    a = registry.get("mimo")
    req = a.request(f0=2.4, substrate="FR4", h=1.6)
    model = a.model(req)
    assert len(model.ports) == 2
    tuner = a.tuner(req, model)
    assert isinstance(tuner, IsolatedPairTuner)
    res = tuner.run(FakePair(s21), {k: model.variable(k).value for k in tuner.knobs})
    assert res.success is ok
    assert "S21" in res.message


def test_rectenna_reaches_the_conjugate_of_the_rectifier() -> None:
    a = registry.get("rectenna")
    req = a.request(f0=2.45, substrate="FR4", h=1.6)
    model = a.model(req)
    tuner = a.tuner(req, model)
    assert isinstance(tuner, ConjugateTuner)
    assert tuner.load_ohm.imag < 0  # a capacitive rectifier: the patch must look inductive
    res = tuner.run(FakePatchSolver(k=2.45 * 28.8), {k: model.variable(k).value for k in tuner.knobs})
    assert res.success, res.message
    z = res.response.zin_at(2.45)
    assert z is not None and transfer_efficiency(z, tuner.load_ohm) >= 0.9


class FakeSwitched:
    """OFF: the main patch resonates at K / L1. ON: patch and extension at K / (L1 + ext + 1)."""

    def __init__(self) -> None:
        self.v: dict[str, float] = {}
        self.k = 2.4 * 28.0

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.v.update(values)

    def solve(self) -> PortResponse:
        v = self.v
        length = v["patch_L1"] + (v["ext_L"] + 1.0 if v["sw_R"] < 10 else 0.0)
        r = 300.0 * math.cos(math.pi * v["inset_y"] / v["patch_L1"]) ** 2
        return PortResponse.from_zin(F, _resonator(self.k / length, r))


def test_reconfigurable_tunes_both_states() -> None:
    a = registry.get("reconfigurable")
    req = a.request(f0=2.4, substrate="FR4", h=1.6, f_on_ghz=1.9)
    model = a.model(req)
    assert [r.name for r in model.rlcs] == ["Switch"]
    tuner = a.tuner(req, model)
    assert isinstance(tuner, SwitchedTuner)
    solver = FakeSwitched()
    solver.set_variables({"sw_R": model.variable("sw_R").value})
    res = tuner.run(solver, {k: model.variable(k).value for k in tuner.knobs})
    assert res.success, res.message
    assert solver.v["sw_R"] > 1e3  # left in the OFF state, the one f0 describes
    assert res.values["patch_L1"] == pytest.approx(28.0, rel=0.012)
    assert res.values["patch_L1"] + res.values["ext_L"] + 1.0 == pytest.approx(2.4 * 28.0 / 1.9, rel=0.016)


def test_the_switch_is_drawn_with_variable_values() -> None:
    a = registry.get("reconfigurable")
    model = a.model(f0=2.4, substrate="FR4", h=1.6)
    h = FakeHfss()
    render(h, model)
    (call,) = [c for c in h.calls if c[0] == "_create_boundary"]
    name, props, kind = call[1]
    assert (name, kind) == ("Switch", "Lumped RLC")
    assert props["Resistance"] == "sw_R" and props["Capacitance"] == "sw_C"
    assert h.vars["sw_R"] == "10000ohm" and h.vars["sw_C"] == "0.2pF"
