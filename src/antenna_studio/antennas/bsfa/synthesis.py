"""Band-notched UWB antenna (BSFA): half-disc monopole with two open stubs on the feed line.

The stubs are a quarter guided wavelength long at the notch and spaced a quarter wavelength
apart, so they form a band-stop filter at ``f_notch``. The disc radius sets the lower band edge.
"""

from __future__ import annotations

import math

from antenna_studio.constants import C_MM_GHZ
from antenna_studio.core.transmission_lines import eps_eff_ms, microstrip_width_mm, open_end_ext

STUB_WIDTH_MM = 1.0


def synth_bsfa(f_notch: float, f_start: float, er: float, h_mm: float) -> dict[str, float]:
    """f_notch: centre of the band-stop notch (GHz); f_start: lower edge of the UWB band (GHz)."""
    W = microstrip_width_mm(er, h_mm)  # 50 ohm feed line
    lam = C_MM_GHZ / f_notch
    ee_f = eps_eff_ms(W / h_mm, er)
    d = lam / math.sqrt(ee_f) / 4.0  # stub spacing = quarter guided wavelength
    Wst = STUB_WIDTH_MM
    ee_s = eps_eff_ms(Wst / h_mm, er)
    Ls = lam / math.sqrt(ee_s) / 4.0 - open_end_ext(Wst / h_mm, ee_s, h_mm) - W / 3.0
    R = 0.2138 * (C_MM_GHZ / f_start) / math.sqrt((er + 1) / 2)  # half-disc radius
    Lf = 35.0 * R / 13.0  # feed line length
    return {
        "wavelength_mm": lam,
        "feed_width_mm": W,
        "disc_radius_mm": R,
        "feed_len_mm": Lf,
        "stub_len_mm": Ls,
        "stub_width_mm": Wst,
        "stub_spacing_mm": d,
        "stub_centre_mm": 0.6857 * Lf,
        "ground_edge_mm": 1.5,
        "air_pad_mm": 100.0 / f_notch,
    }
