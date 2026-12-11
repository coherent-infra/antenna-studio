"""U-slot patch: synthesis, layout, and a tuner whose ranges keep the geometry sound."""

from __future__ import annotations

import itertools
from collections.abc import Mapping

import numpy as np
import pytest

from antenna_studio.antennas.uslot_patch.synthesis import recommended_h_mm, synth_uslot_patch
from antenna_studio.core import registry
from antenna_studio.core.errors import DesignInputError
from antenna_studio.core.geometry import Model
from antenna_studio.core.results import PortResponse
from antenna_studio.solver.aedt.render import check_tunable
from antenna_studio.tuning.dual import DualResonanceTuner, resistance_peaks

THICK = {"f0": "5.8GHz", "substrate": "Custom", "er": 1.07, "tand": 0.001, "h": "4.5mm"}  # foam, 0.087 lambda0


def _layout(m: Model, values: dict[str, float]) -> None:
    """The probe strip lies between the U's arms, above its base, and the U lies inside the patch."""
    values = m.values(**values)
    patch = m.shape("Patch")
    outer = m.points(patch, values)
    (slot,) = patch.holes  # type: ignore[union-attr]
    from antenna_studio.core.geometry import Polygon

    u = m.points(Polygon("U", slot), values)
    xs_p, ys_p = [p[0] for p in outer], [p[1] for p in outer]
    xs_u, ys_u = [p[0] for p in u], [p[1] for p in u]
    assert min(xs_p) < min(xs_u) and max(xs_u) < max(xs_p)
    assert min(ys_p) < min(ys_u) and max(ys_u) < max(ys_p)
    v = values
    inner_half = v["slot_ws"] / 2 - v["slot_t"]
    assert 2 * v["probe_r"] < inner_half  # the strip clears the arms
    assert min(ys_p) < 0 < max(ys_p)  # the probe (y = 0) is on the patch
    base_top = min(p[1] for p in u if abs(p[0]) <= inner_half + 1e-9)
    assert base_top < 0  # the probe is above the base


def test_synthesis_places_two_resonances_around_f0_on_a_thick_board() -> None:
    notes: list[str] = []
    d = synth_uslot_patch(5.8, 1.07, 4.5, notes=notes)
    assert notes == []  # thick enough: no warning
    assert d["patch_W_mm"] == pytest.approx(1.045 * 25.403, abs=0.02)  # the standard width, 4.5 % wider
    assert d["feed_frac"] == 1.0  # the probe at the U's open end
    assert d["probe_radius_mm"] == pytest.approx(0.37 * 4.5)  # a thick probe on a thick board
    assert d["band_low_ghz"] == pytest.approx(5.365) and d["band_high_ghz"] == pytest.approx(6.235)
    assert d["slot_base_y_mm"] + d["slot_arm_mm"] < d["patch_L_mm"]
    # the slot path (two arms plus the base, less two widths): half a wavelength at 0.92 f0, calibrated
    path = 2 * d["slot_arm_mm"] + d["slot_base_mm"] - 2 * d["slot_width_mm"]
    assert path * 2 * d["eps_eff"] ** 0.5 == pytest.approx(0.954 * 299.792458 / (0.92 * 5.8), rel=1e-6)


def test_thin_or_high_permittivity_boards_get_a_note() -> None:
    notes: list[str] = []
    synth_uslot_patch(2.45, 4.4, 1.6, notes=notes)
    assert any("thin" in n for n in notes) and any("low-permittivity" in n for n in notes)
    assert recommended_h_mm(2.45, 4.4) == pytest.approx(0.08 * 299.792458 / 2.45)  # 0.08 lambda0
    notes = []
    synth_uslot_patch(5.8, 2.2, 3.175, notes=notes)  # 0.061 lambda0: too thin for a wide band in HFSS
    assert any("thin" in n for n in notes)


def test_bandwidth_parameter_sets_the_tuned_band() -> None:
    d = registry.get("uslot_patch")
    req = d.request(**THICK, bw_pct=20)
    t = d.tuner(req, d.model(req))
    assert isinstance(t, DualResonanceTuner)
    assert t.band == pytest.approx((5.22, 6.38))
    with pytest.raises(DesignInputError):
        d.synthesize(d.request(**THICK, bw_pct=60))


def test_model_is_drawn_from_the_probe_and_tunable() -> None:
    d = registry.get("uslot_patch")
    req = d.request(**THICK)
    m = d.model(req)
    port = m.ports[0]
    assert port.start == (0, 0, 0)
    assert m.points(m.shape("Probe"))[2][2] == pytest.approx(4.5)  # the strip reaches the patch
    t = d.tuner(req, m)
    check_tunable(m, t.knobs)  # no knob moves the port
    _layout(m, {})
    # every corner of the tuning box keeps the layout sound
    for corner in itertools.product(*[(v.lo, v.hi) for v in t.variables]):
        _layout(m, dict(zip(t.knobs, corner, strict=True)))


def test_tuner_places_the_modes_with_three_dimensions_and_matches_with_two() -> None:
    d = registry.get("uslot_patch")
    req = d.request(**THICK)
    t = d.tuner(req, d.model(req))
    assert isinstance(t, DualResonanceTuner)
    assert [(v.name, v.frequency) for v in t.variables] == [
        ("slot_ls", True),
        ("slot_ws", True),
        ("patch_L", True),
        ("feed_f", False),
        ("slot_t", False),
    ]
    assert t.place_vars == ("slot_ls", "slot_ws", "patch_L")
    assert t.f0_ghz == 5.8 and t.target_db == -10
    assert t.targets() == pytest.approx((5.5825, 6.0175))


# ------------------------------------------------------------------ the two-mode tuner on a stand-in
class TwoModes:
    """Two parallel resonators in series with a probe inductance: the slot mode set by the slot path
    (2 slot_ls + slot_ws - 2 t), the patch mode by patch_L + 2 dl; feed_f sets both resistances."""

    def __init__(self, values: dict[str, float], t: float, dl: float, eps: float) -> None:
        self.vars = dict(values)
        self.t, self.dl, self.k = t, dl, 299.792458 / (2 * eps**0.5)
        self.solves = 0

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.vars.update(values)

    def solve(self) -> PortResponse:
        self.solves += 1
        v = self.vars
        f1 = self.k / (2 * v["slot_ls"] + v["slot_ws"] - 2 * self.t)
        f2 = self.k / (v["patch_L"] + 2 * self.dl)
        r = 70 * (1.7 - v["feed_f"])  # ~50 ohm near feed_f = 1
        f = np.linspace(4.06, 7.54, 349)
        z = r / (1 + 1j * 9 * (f / f1 - f1 / f)) + r / (1 + 1j * 9 * (f / f2 - f2 / f)) + 1j * 0.0 * f
        return PortResponse.from_zin(f, z)


def test_resistance_peaks_find_weak_and_strong_modes() -> None:
    f = np.linspace(4, 8, 401)
    z = 120 / (1 + 1j * 20 * (f / 5 - 5 / f)) + 15 / (1 + 1j * 5 * (f / 7 - 7 / f))
    peaks = resistance_peaks(PortResponse.from_zin(f, z))
    assert len(peaks) == 2
    assert peaks[0] == pytest.approx(5.0, abs=0.02) and peaks[1] == pytest.approx(7.0, abs=0.1)
    assert resistance_peaks(PortResponse(f, np.full_like(f, -1.0))) == []  # no impedance, no peaks


def test_dual_tuner_places_both_modes_and_matches_the_band() -> None:
    d = registry.get("uslot_patch")
    req = d.request(**THICK)
    m = d.model(req)
    t = d.tuner(req, m)
    syn = d.synthesize(req)
    start = {k: m.variable(k).value for k in t.knobs}
    start["slot_ls"] *= 1.12  # the slot mode starts well below its target, as HFSS showed
    fake = TwoModes(start, syn["slot_width_mm"], syn["fringe_mm"], syn["eps_eff"])
    res = t.run(fake, start)
    assert res.success, res.message
    f_low, f_high = t.modes(res.response)
    lo, hi = t.band or (0, 0)
    assert f_low is not None and f_high is not None
    assert 0.95 * lo < f_low <= f_high < 1.05 * hi  # a mode may sit just outside the band it matches
    assert fake.solves <= 25
