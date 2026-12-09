"""Microstrip-fed half-wave slot in the ground plane.

The open-ended feed line crosses the slot off its centre (the offset sets the resistance) and runs
on as an open stub (sets the reactance).
"""

from __future__ import annotations

from antenna_studio.constants import C_MM_GHZ, Z0_OHM
from antenna_studio.core.transmission_lines import eps_eff_ms, microstrip_width_mm, open_end_ext, slotline_ratio

OFFSET0 = 0.15  # starting feed offset from the slot centre, as a fraction of the slot length
OFFSET_MAX = 0.35  # largest offset; beyond it the feed nears the slot end
ZT_RANGE = (25.0, 120.0)  # realisable quarter-wave transformer impedances (ohm)


def synth_slot(f0_ghz: float, er: float, h_mm: float) -> dict[str, float]:
    lam = C_MM_GHZ / f0_ghz
    W = microstrip_width_mm(er, h_mm)  # 50 ohm feed line
    wh = W / h_mm
    ee_f = eps_eff_ms(wh, er)
    lam_g = lam / ee_f**0.5
    slot_W = max(1.0, 0.04 * lam)
    ratio = slotline_ratio(er, slot_W, h_mm, lam)
    slot_L = 0.47 * lam * ratio  # a little under half a slot wavelength (end effect)
    stub = max(1.0, 0.25 * lam_g - open_end_ext(wh, ee_f, h_mm))  # measured from the slot centre line
    offset = OFFSET0 * slot_L
    return {
        "wavelength_mm": lam,
        "feed_width_mm": W,
        "feed_len_mm": max(8.0, 0.25 * lam_g) + 0.30 * lam_g,  # room for a quarter-wave transformer
        "xfmr_Z_ohm": Z0_OHM,  # starts as plain 50 ohm line (transformer off)
        "xfmr_width_mm": W,
        "xfmr_len_mm": 0.25 * lam_g,
        "slot_L_mm": slot_L,
        "slot_W_mm": slot_W,
        "feed_offset_mm": offset,
        "stub_len_mm": stub,
        "guided_wl_mm": lam_g,
        "slot_wl_ratio": ratio,
        "eps_eff_slot": 1.0 / ratio**2,
        "eps_eff_feed": ee_f,
        "sub_W_mm": slot_L + 2 * offset + 0.4 * lam,
        "sub_top_mm": 0.4 * lam,
    }
