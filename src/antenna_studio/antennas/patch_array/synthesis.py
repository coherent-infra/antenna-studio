"""1×N inset-fed patch array (N = 2 or 4) with a corporate feed whose impedances are known.

Every element is the plain 50 Ω inset patch (the same element as the single patch). Its 50 Ω
line runs from the feed point at the bottom of the inset notch to the start of a quarter-wave
70.7 Ω transformer (``tl``) that meets the pair junction; the 50 Ω part (``branch``) is a whole
number of half guided wavelengths, so at f0 the transformer sees exactly the element impedance
Z_el. The feed point moves with the inset depth, so the junction moves with it and ``branch``
stays fixed; the 50 Ω input line takes up the difference.

* 1×2: each transformer turns Z_el into 70.7² / Z_el; the two in parallel give
  Z_in = 2500 / Z_el (50 Ω when the elements are matched).
* 1×4: each pair junction is 2500 / Z_el. A 50 Ω line, again whole half-waves long, carries it
  to a second pair of 70.7 Ω transformers at the centre: Z_in = Z_el.

Because Z_in maps to Z_el in closed form, the tuner reads Z_in and sets the shared inset depth
directly, as for a single patch.

This replaces the original script's network (50 Ω stems and buses of arbitrary length, one
quarter-wave 35.4 Ω transformer), whose branches transformed any element mismatch unpredictably:
in HFSS its input resistance stayed near 18 Ω whatever the transformer length. A first redesign
with 100 Ω elements failed too: a thin 100 Ω line in the inset notch does not follow the cavity
model (one such element measured 7-21 Ω at 2.4 GHz).

Elements sit along X at 0.75 λ0 (or the patch width plus 10 mm, if larger).
"""

from __future__ import annotations

import math

from antenna_studio.antennas.patch.synthesis import patch_synthesis
from antenna_studio.constants import C_MM_GHZ, Z0_OHM
from antenna_studio.core.transmission_lines import eps_eff_ms, microstrip_width_mm

Z_XFMR_OHM = Z0_OHM * math.sqrt(2)  # 70.7 ohm: 50 -> 100 ohm, and two 100 ohm branches make 50 ohm


def _half_waves(span: float, lam_g: float, min_stub: float) -> int:
    """Smallest n with n λg/2 ≥ span + min_stub."""
    return max(1, math.ceil((span + min_stub) / (lam_g / 2)))


def synth_patch_array(
    f0_ghz: float, er: float, h_mm: float, ne: int, notes: list[str] | None = None
) -> dict[str, float]:
    p = patch_synthesis(f0_ghz * 1e9, er, h_mm, notes=notes)
    lam = C_MM_GHZ / f0_ghz
    L = p["patch_L_mm"]
    inset = p["inset_depth_mm"]
    w50 = p["feed_width_mm"]
    lam_g50 = lam / math.sqrt(eps_eff_ms(w50 / h_mm, er))
    xf_w = microstrip_width_mm(er, h_mm, Z_XFMR_OHM)
    tl = lam / math.sqrt(eps_eff_ms(xf_w / h_mm, er)) / 4
    spacing = max(0.75 * lam, p["patch_W_mm"] + 10.0, 2 * tl + 2 * w50)

    # level 1: feed point -> up the notch (inset) -> stem down -> across to the transformer.
    # Room for the deepest inset the tuner may set (0.45 L, with L up to 1.33x) plus a 3 mm stem.
    across = spacing / 2 - tl
    n1 = _half_waves(across + 0.45 * 1.33 * L, lam_g50, 3.0)
    branch = n1 * lam_g50 / 2
    stem = branch - across - inset  # at the synthesized inset
    stem_max = branch - across  # with no inset
    feed_ext = max(8.0, 0.15 * lam_g50)
    if ne == 2:
        n2, drop = 0, 0.0
        feed_len = stem_max + feed_ext
    else:
        # level 2: pair junction -> drop -> across to the centre transformer = n2 λg50/2
        n2 = _half_waves(spacing - tl, lam_g50, max(3.0, 2 * w50))
        drop = n2 * lam_g50 / 2 - (spacing - tl)
        feed_len = stem_max + drop + feed_ext
    return {
        "elements": float(ne),
        "patch_W_mm": p["patch_W_mm"],
        "patch_L_mm": L,
        "eps_eff": p["eps_eff"],
        "R_edge_ohm": p["R_edge_ohm"],
        "inset_depth_mm": inset,
        "feed_width_mm": w50,
        "xfmr_Z_ohm": Z_XFMR_OHM,
        "xfmr_width_mm": xf_w,
        "xfmr_len_mm": tl,
        "spacing_mm": spacing,
        "branch_mm": branch,
        "branch_half_waves": float(n1),
        "stem_mm": stem,
        "drop_mm": drop,
        "drop_half_waves": float(n2),
        "feed_len_mm": feed_len,
        "sub_X_mm": (ne - 1) * spacing + p["patch_W_mm"] + 6 * h_mm,
    }
