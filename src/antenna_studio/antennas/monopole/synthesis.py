"""Quarter-wave monopole: wire over a ground disc, or a printed strip fed by microstrip."""

from __future__ import annotations

import math

from antenna_studio.antennas.dipole.synthesis import wire_params
from antenna_studio.constants import C_MM_GHZ
from antenna_studio.core.transmission_lines import microstrip_width_mm, strip_eps_eff


def synth_monopole(f0_ghz: float) -> dict[str, float]:
    lam, r, gap = wire_params(f0_ghz)
    return {
        "wavelength_mm": lam,
        "monopole_len_mm": 0.235 * lam,
        "ground_radius_mm": 0.5 * lam,
        "wire_radius_mm": r,
        "feed_gap_mm": gap,
    }


def synth_printed_monopole(f0_ghz: float, er: float, h_mm: float) -> dict[str, float]:
    lam = C_MM_GHZ / f0_ghz
    ee = strip_eps_eff(er, h_mm, lam)
    return {
        "wavelength_mm": lam,
        "eps_eff_estimate": ee,
        "monopole_len_mm": 0.24 * lam / math.sqrt(ee),
        "monopole_width_mm": 0.08 * lam,
        "feed_width_mm": microstrip_width_mm(er, h_mm),
        "feed_len_mm": 0.3 * lam,
        "ground_gap_mm": max(1.0, 0.02 * lam),
        "sub_W_mm": 0.4 * lam,
        "margin_mm": 0.05 * lam,
    }
