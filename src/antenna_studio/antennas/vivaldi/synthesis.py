"""Antipodal Vivaldi: two exponentially flared arms, one on each face of the substrate.

``f0`` is the lower edge of the band; the target band is f0 to 3·f0. Radiation goes along +X.
The sizes come from HFSS (FR4 at 2.4 GHz, RO4003C at 3.1 GHz): a flare about 2 lambda0 k long
and 1.2 lambda0 k wide, a feed section 0.3 guided wavelength long and a ground strip only twice
the feed width put the -10 dB band edge at or below f0 and keep S11 under -10 dB up to 3 f0.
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
    A = 0.61 * lam * k  # half of the aperture height
    Ls = 2.03 * lam * k  # flare (taper) length: with A, sets the lower cutoff (HFSS, FR4: below f0)
    xs = max(6.0, 0.30 * lam_g)  # straight 50 ohm feed section
    return {
        "wavelength_mm": lam,
        "feed_width_mm": W,
        "gnd_strip_mm": 2.0 * W,  # narrow: in HFSS a 3 W strip left -8 dB near f0, 4 W -3 dB
        "feed_len_mm": xs,
        "taper_len_mm": Ls,
        "half_aperture_mm": A,
        "inner_half_ap_mm": 0.75 * A,
        "rate_rn": 5.6,
        "board_L_mm": xs + Ls,
        "board_W_mm": 2 * A + 2 * 2.0,
    }
