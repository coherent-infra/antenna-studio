"""Synthesis against textbook values and physical sanity checks (independent of the reference data)."""

from __future__ import annotations

import math

import pytest

from antenna_studio.antennas.patch.synthesis import inset_depth, patch_synthesis
from antenna_studio.constants import C_MM_GHZ, wavelength_mm
from antenna_studio.core import registry
from antenna_studio.core.transmission_lines import eps_eff_ms, microstrip_width_mm, slotline_ratio


def test_single_speed_of_light() -> None:
    assert pytest.approx(299.792458, abs=1e-12) == C_MM_GHZ
    assert wavelength_mm(1.0) == pytest.approx(299.792458)
    with pytest.raises(ValueError, match="> 0"):
        wavelength_mm(0)


def test_balanis_example_14_1() -> None:
    """Balanis, Antenna Theory, example 14.1: f = 10 GHz, er = 2.2, h = 0.1588 cm.
    Book (c = 3e8): W = 1.186 cm, eps_eff = 1.972, L = 0.906 cm."""
    d = patch_synthesis(10e9, 2.2, 1.588)
    assert d["patch_W_mm"] == pytest.approx(11.86, rel=2e-3)
    assert d["eps_eff"] == pytest.approx(1.972, abs=1e-3)
    assert d["patch_L_mm"] == pytest.approx(9.06, rel=2e-3)


def test_inset_brings_edge_resistance_to_50_ohm() -> None:
    d = patch_synthesis(2.45e9, 4.4, 1.6)
    zin = d["R_edge_ohm"] * math.cos(math.pi * d["inset_depth_mm"] / d["patch_L_mm"]) ** 2
    assert zin == pytest.approx(50.0, rel=1e-9)


def test_inset_depth_below_target_is_clamped_with_a_note() -> None:
    """acos(sqrt(Z0/R)) would be undefined; the feed goes to the edge with an explanation."""
    notes: list[str] = []
    assert inset_depth(10.0, 40.0, 50.0, notes) == 0.0
    assert notes and "quarter-wave transformer" in notes[0]


@pytest.mark.parametrize(
    ("er", "h", "expected_w"),
    [(4.4, 1.6, 3.06), (3.55, 0.813, 1.80), (2.2, 1.575, 4.85)],
)
def test_50_ohm_microstrip_width(er: float, h: float, expected_w: float) -> None:
    assert microstrip_width_mm(er, h) == pytest.approx(expected_w, abs=0.03)


def test_effective_permittivity_bounds() -> None:
    for er in (2.2, 3.55, 4.4, 10.2):
        for wh in (0.2, 1.0, 3.0, 10.0):
            assert 1 < eps_eff_ms(wh, er) < er


def test_slotline_ratio_is_clamped() -> None:
    assert 0.45 <= slotline_ratio(4.4, 4.0, 1.6, 120.0) <= 0.98


def test_quarter_wave_monopole_and_half_wave_dipole() -> None:
    lam = wavelength_mm(1.0)
    assert registry.get("monopole").synthesize(f0=1.0)["monopole_len_mm"] == pytest.approx(0.235 * lam)
    assert registry.get("dipole").synthesize(f0=1.0)["dipole_total_mm"] == pytest.approx(0.475 * lam)


def test_horn_gain_is_respected() -> None:
    """Optimum horn: G = 0.51 * 4π a1 b1 / λ² (Balanis 13-56) within 1 dB of the design gain
    (the 1.2a/1.2b floors and the 25° flare limit can only enlarge the aperture)."""
    for g in (12.0, 15.0, 20.0):
        d = registry.get("horn").synthesize(f0=10.0, gain_db=g)
        lam = d["wavelength_mm"]
        g_est = 10 * math.log10(0.51 * 4 * math.pi * d["horn_a1_mm"] * d["horn_b1_mm"] / lam**2)
        assert g - 0.2 < g_est < g + 1.0


def test_lpda_covers_the_band() -> None:
    d = registry.get("lpda").synthesize(f0=0.5)
    lam_lo = wavelength_mm(0.5)
    assert d["longest_len_mm"] == pytest.approx(lam_lo / 2)
    assert d["shortest_len_mm"] < wavelength_mm(1.0) / 2  # shorter than λ/2 at the top of the band


def test_cp_cut_ratio_within_tuning_range() -> None:
    from antenna_studio.antennas.cp_patch.synthesis import CUT_RANGE

    for f in (1.5, 2.45, 5.8):
        r = registry.get("cp_patch").synthesize(f0=f, substrate="FR4", h=1.6)["cut_ratio"]
        assert CUT_RANGE[0] <= r <= CUT_RANGE[1]
