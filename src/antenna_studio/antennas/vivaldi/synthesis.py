"""Antipodal Vivaldi: two exponentially flared arms, one on each face of the substrate.

``f0`` is the lower edge of the band; the target band is f0 to 3·f0. Radiation goes along +X.
"""

from __future__ import annotations

import math

from antenna_studio.constants import C_MM_GHZ
from antenna_studio.core.transmission_lines import eps_eff_ms, microstrip_width_mm

BAND_FACTOR = 3.0  # upper edge of the target band = BAND_FACTOR * f0


def synth_vivaldi(f0_ghz: float, er: float, h_mm: float) -> dict[str, float]:
    lam = C_MM_GHZ / f0_ghz
    k = 1.0 / ((er + 1) / 2.0) ** 0.25  # mild size reduction on the substrate
    W = microstrip_width_mm(er, h_mm)
    lam_g = lam / math.sqrt(eps_eff_ms(W / h_mm, er))
    A = 0.30 * lam * k  # half of the aperture height
    Ls = 1.00 * lam * k  # flare (taper) length
    xs = max(6.0, 0.15 * lam_g)  # straight 50 ohm feed section
    return {
        "wavelength_mm": lam,
        "feed_width_mm": W,
        "gnd_strip_mm": 3.0 * W,
        "feed_len_mm": xs,
        "taper_len_mm": Ls,
        "half_aperture_mm": A,
        "inner_half_ap_mm": 0.80 * A,
        "rate_rn": 4.5,
        "board_L_mm": xs + Ls,
        "board_W_mm": 2 * A + 2 * 2.0,
    }
