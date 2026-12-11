"""Band-notched UWB antenna (BSFA): half-disc monopole with two coupled strips beside the feed line.

Each strip is a half guided wavelength long at the notch and lies a narrow gap from the 50 ohm
line, one on each side: a high-Q resonator that takes power off the line only near its
resonance, so it cuts a narrow notch at ``f_notch`` and leaves the band around it matched. (Open
stubs wired onto the line cut a stop band tens of percent wide, which in HFSS left the whole band
from 0.8 to 1.2 x f_notch unmatched.) The disc radius sets the lower band edge; the feed, and the
partial ground under it, run 1.6 disc radii, enough to hold the strips.
"""

from __future__ import annotations

import math

from antenna_studio.constants import C_MM_GHZ
from antenna_studio.core.transmission_lines import eps_eff_ms, microstrip_width_mm, open_end_ext

STRIP_WIDTH_MM = 1.5
STRIP_GAP_MM = 0.2  # from the feed line's edge
GROUND_GAP_MM = 1.5  # ground edge, from the feed line's start
GROUND_NOTCH_MM = 2.5  # notch in the ground under the start of the feed
FEED_PER_RADIUS = 1.6  # feed (and ground) length over the disc radius, from HFSS


def synth_bsfa(f_notch: float, f_start: float, er: float, h_mm: float) -> dict[str, float]:
    """f_notch: centre of the band-stop notch (GHz); f_start: lower edge of the UWB band (GHz)."""
    W = microstrip_width_mm(er, h_mm)  # 50 ohm feed line
    lam = C_MM_GHZ / f_notch
    Wst = STRIP_WIDTH_MM
    ee_s = eps_eff_ms(Wst / h_mm, er)
    Ls = lam / math.sqrt(ee_s) / 2.0 - 2 * open_end_ext(Wst / h_mm, ee_s, h_mm)
    R = 0.2138 * (C_MM_GHZ / f_start) / math.sqrt((er + 1) / 2)  # half-disc radius
    clear = GROUND_GAP_MM + GROUND_NOTCH_MM  # the strips start past the ground notch
    Lf = max(FEED_PER_RADIUS * R, clear + Ls + 1.0)
    return {
        "wavelength_mm": lam,
        "feed_width_mm": W,
        "disc_radius_mm": R,
        "feed_len_mm": Lf,
        "strip_len_mm": Ls,
        "strip_width_mm": Wst,
        "strip_gap_mm": STRIP_GAP_MM,
        "strip_centre_mm": (clear + Lf) / 2,
        "ground_edge_mm": GROUND_GAP_MM,
        "ground_notch_mm": GROUND_NOTCH_MM,
        "air_pad_mm": 100.0 / f_notch,
    }
