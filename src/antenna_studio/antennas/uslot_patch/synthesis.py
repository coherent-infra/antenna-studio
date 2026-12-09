"""Wideband U-slot patch: inset-fed patch with a U-shaped slot open towards the feed edge."""

from __future__ import annotations

from antenna_studio.antennas.patch.synthesis import patch_synthesis
from antenna_studio.constants import C_MM_GHZ, INSET_GAP_MM

ARM_RANGE = (0.25, 0.60)  # arm length as a fraction of the patch length (tuning limits)


def synth_uslot_patch(f0_ghz: float, er: float, h_mm: float, notes: list[str] | None = None) -> dict[str, float]:
    d = dict(patch_synthesis(f0_ghz * 1e9, er, h_mm, notes=notes))
    d["patch_L_mm"] *= 0.95  # the slot lowers the resonance a little
    lam = C_MM_GHZ / f0_ghz
    ws = max(1.0, 0.012 * lam)  # slot width
    clear = d["feed_width_mm"] / 2 + INSET_GAP_MM + 2.0  # arms must stay clear of the feed notch
    d["slot_width_mm"] = ws
    d["slot_arm_ratio"] = 0.45  # arm length / patch length (tuned)
    d["slot_outer_half_mm"] = max(0.225 * d["patch_W_mm"], clear + ws)
    d["slot_top_ratio"] = 0.75  # base of the U at 0.75 of the patch length
    return d
