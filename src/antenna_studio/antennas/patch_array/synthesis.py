"""1×N inset-fed patch array (N = 2 or 4) with a binary corporate feed.

Elements sit along X at 0.75 λ0. Each junction splits 50 Ω into two 50 Ω branches (25 Ω in
parallel), matched back to 50 Ω by a quarter-wave 35.4 Ω (= 50/√2) line.
"""

from __future__ import annotations

import math

from antenna_studio.antennas.patch.synthesis import patch_synthesis
from antenna_studio.constants import C_MM_GHZ, Z0_OHM
from antenna_studio.core.transmission_lines import eps_eff_ms, microstrip_width_mm


def synth_patch_array(
    f0_ghz: float, er: float, h_mm: float, ne: int, notes: list[str] | None = None
) -> dict[str, float]:
    p = patch_synthesis(f0_ghz * 1e9, er, h_mm, notes=notes)
    lam = C_MM_GHZ / f0_ghz
    W50 = p["feed_width_mm"]
    lam_g = lam / math.sqrt(eps_eff_ms(W50 / h_mm, er))
    xf_w = microstrip_width_mm(er, h_mm, Z0_OHM / math.sqrt(2))
    lam_gt = lam / math.sqrt(eps_eff_ms(xf_w / h_mm, er))
    levels = 1 if ne == 2 else 2
    spacing = max(0.75 * lam, p["patch_W_mm"] + 10.0)
    stem = max(5.0, 0.15 * lam_g)
    leg = max(3.0, 0.10 * lam_g) if ne == 4 else 0.0
    feed_ext = max(8.0, 0.15 * lam_g)
    return {
        "elements": float(ne),
        "patch_W_mm": p["patch_W_mm"],
        "patch_L_mm": p["patch_L_mm"],
        "eps_eff": p["eps_eff"],
        "inset_depth_mm": p["inset_depth_mm"],
        "feed_width_mm": W50,
        "xfmr_width_mm": xf_w,
        "xfmr_len_mm": lam_gt / 4.0,
        "guided_wl_xfmr_mm": lam_gt,
        "spacing_mm": spacing,
        "stem_mm": stem,
        "leg_mm": leg,
        "feed_len_mm": stem + levels * 0.40 * lam_gt + leg + feed_ext,
        "sub_X_mm": (ne - 1) * spacing + p["patch_W_mm"] + 6 * h_mm,
    }
