"""Frequency-reconfigurable patch: main patch plus an extension joined through a switch.

Switch OFF: only the main patch radiates, at f_off (the higher frequency). Switch ON: the
extension is connected and the longer patch resonates at f_on (lower).
"""

from __future__ import annotations

import math

from antenna_studio.antennas.patch.synthesis import patch_synthesis
from antenna_studio.constants import C_MM_GHZ

SW_GAP_MM = 1.0  # gap between the main patch and the extension


def synth_reconf(
    f_off_ghz: float, f_on_ghz: float, er: float, h_mm: float, notes: list[str] | None = None
) -> dict[str, float]:
    d = dict(patch_synthesis(f_off_ghz * 1e9, er, h_mm, notes=notes))
    L1 = d["patch_L_mm"]
    L_on = patch_synthesis(f_on_ghz * 1e9, er, h_mm)["patch_L_mm"]
    gsw = SW_GAP_MM
    le0 = max(2.0, L_on - L1 - gsw)
    lam_g = C_MM_GHZ / f_off_ghz / math.sqrt(d["eps_eff"])
    d["patch_L1_mm"] = L1
    d["ext_L_mm"] = le0
    d["ext_L_min_mm"] = 0.3 * le0
    d["ext_L_max_mm"] = 2.0 * le0 + 5.0
    d["sw_gap_mm"] = gsw
    d["freq_off_GHz"] = f_off_ghz
    d["freq_on_GHz"] = f_on_ghz
    d["feed_len_mm"] = 1.3 * L1 + max(6.0, 0.1 * lam_g)  # fixed: port and switch never move
    d["sub_W_mm"] = d["patch_W_mm"] + 6 * h_mm
    return d
